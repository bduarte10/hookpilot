"""Database-enforced idempotent webhook ingestion."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.models.webhook import WebhookEvent
from hookpilot.services.event_bus import event_bus
from hookpilot.services.schema_drift import evaluate_and_record_drift
from hookpilot.services.time_utils import as_utc, utc_now


async def ingest_webhook_event(
    session: AsyncSession,
    *,
    endpoint_id: uuid.UUID,
    payload: dict[str, Any],
    headers: dict[str, str],
    idempotency_key: str,
    event_type: str,
    now: datetime | None = None,
) -> tuple[WebhookEvent, bool]:
    """Persist a webhook event idempotently, returning (event, deduplicated)."""
    received_at = as_utc(now) if now is not None else utc_now()
    event = WebhookEvent(
        endpoint_id=endpoint_id,
        idempotency_key=idempotency_key,
        event_type=event_type,
        payload=payload,
        headers=headers,
        signature_valid=True,
        status="pending",
        attempt_count=0,
        next_attempt_at=received_at,
        created_at=received_at,
        updated_at=received_at,
    )
    session.add(event)
    try:
        await session.commit()
        await session.refresh(event)
    except IntegrityError:
        await session.rollback()
        stmt = select(WebhookEvent).where(
            WebhookEvent.endpoint_id == endpoint_id,
            WebhookEvent.idempotency_key == idempotency_key,
        )
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is None:
            raise
        return existing, True

    event_id = event.id
    event_bus.publish(
        "event_ingested",
        {
            "event_id": str(event_id),
            "endpoint_id": str(endpoint_id),
            "event_type": event_type,
            "status": "pending",
        },
    )

    drift_alert = await evaluate_and_record_drift(
        session,
        endpoint_id=endpoint_id,
        event_id=event_id,
        event_type=event_type,
        payload=payload,
        now=received_at,
    )
    if drift_alert is not None:
        event_bus.publish(
            "schema_drift_detected",
            {
                "alert_id": str(drift_alert.id),
                "endpoint_id": str(endpoint_id),
                "event_id": str(event_id),
                "event_type": event_type,
                "severity": drift_alert.severity,
                "diff_count": len(drift_alert.diffs),
            },
        )

    await session.refresh(event)
    return event, False
