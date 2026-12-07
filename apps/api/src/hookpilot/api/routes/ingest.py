"""Inbound webhook ingestion route with HMAC validation and idempotency."""

from __future__ import annotations

import json
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.config import Settings, get_settings
from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import Endpoint
from hookpilot.schemas.event import EventStatus, IngestResponse
from hookpilot.services.hmac_auth import verify_signature
from hookpilot.services.ingest import ingest_webhook_event

REDACTED_HEADERS = frozenset(
    {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key"}
)

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post(
    "/{endpoint_slug}",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="ingestWebhook",
)
async def ingest_webhook(
    endpoint_slug: str,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> IngestResponse:
    """Verify HMAC signature + anti-replay window and persist webhook idempotently."""
    stmt = select(Endpoint).where(Endpoint.slug == endpoint_slug)
    endpoint = (await session.execute(stmt)).scalar_one_or_none()
    if endpoint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Endpoint '{endpoint_slug}' not found.",
        )
    if not endpoint.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Endpoint '{endpoint_slug}' is inactive.",
        )

    idempotency_key = request.headers.get("x-idempotency-key") or request.headers.get(
        "x-webhook-id"
    )
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-Idempotency-Key (or X-Webhook-Id) header.",
        )
    idempotency_key = idempotency_key.strip()
    if len(idempotency_key) > 255:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Idempotency-Key exceeds maximum length of 255 characters.",
        )

    raw_body = await request.body()
    verification = verify_signature(
        raw_body=raw_body,
        signature_header=request.headers.get("x-hookpilot-signature"),
        timestamp_header=request.headers.get("x-hookpilot-timestamp"),
        active_secret=endpoint.signing_secret,
        previous_secret=endpoint.previous_secret,
        previous_secret_expires_at=endpoint.previous_secret_expires_at,
        tolerance_seconds=settings.hmac_tolerance_seconds,
    )
    if not verification.valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=verification.reason or "Webhook signature verification failed.",
        )

    try:
        decoded: Any = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook body must be valid UTF-8 JSON.",
        ) from exc

    if not isinstance(decoded, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook JSON body must be a JSON object.",
        )

    payload: dict[str, Any] = decoded
    event_type = (
        request.headers.get("x-hookpilot-event-type")
        or (str(payload["type"]) if isinstance(payload.get("type"), str) else None)
        or "webhook.received"
    ).strip()
    if len(event_type) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Event type exceeds maximum length of 120 characters.",
        )
    captured_headers = {
        k.lower(): ("[REDACTED]" if k.lower() in REDACTED_HEADERS else v)
        for k, v in request.headers.items()
    }

    event, deduplicated = await ingest_webhook_event(
        session,
        endpoint_id=endpoint.id,
        payload=payload,
        headers=captured_headers,
        idempotency_key=idempotency_key,
        event_type=event_type,
    )

    if deduplicated:
        response.status_code = status.HTTP_200_OK

    return IngestResponse(
        event_id=event.id,
        endpoint_id=event.endpoint_id,
        idempotency_key=event.idempotency_key,
        status=cast(EventStatus, event.status),
        deduplicated=deduplicated,
        received_at=event.created_at,
    )
