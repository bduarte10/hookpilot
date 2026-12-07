"""Delivery batch processing and Dead Letter Queue (DLQ) replay routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.api.routes.events import to_event_read
from hookpilot.config import Settings, get_settings
from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import WebhookEvent
from hookpilot.schemas.dlq import (
    DeliveryProcessRequest,
    DeliveryProcessResponse,
    DlqBatchReplayRequest,
    DlqReplayRequest,
    DlqReplayResponse,
)
from hookpilot.schemas.event import WebhookEventListResponse
from hookpilot.services.delivery import (
    process_due_deliveries,
    replay_dead_letter_batch,
    replay_dead_letter_event,
)

router = APIRouter(tags=["dlq"])


@router.post(
    "/deliveries/process",
    response_model=DeliveryProcessResponse,
    operation_id="processDeliveries",
)
async def trigger_delivery_processing(
    body: DeliveryProcessRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> DeliveryProcessResponse:
    """Process due pending/retrying deliveries immediately and return batch counts."""
    request_body = body if body is not None else DeliveryProcessRequest()
    summary = await process_due_deliveries(
        session,
        limit=request_body.limit,
        timeout_seconds=settings.delivery_timeout_seconds,
    )
    return DeliveryProcessResponse(
        processed=summary.processed,
        delivered=summary.delivered,
        retrying=summary.retrying,
        dead_lettered=summary.dead_lettered,
        skipped_circuit_open=summary.skipped_circuit_open,
    )


@router.get(
    "/dlq",
    response_model=WebhookEventListResponse,
    operation_id="listDeadLetterEvents",
)
async def list_dead_letter_events(
    endpoint_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> WebhookEventListResponse:
    """List events currently in the Dead Letter Queue (status=dead_letter)."""
    stmt = select(WebhookEvent).where(WebhookEvent.status == "dead_letter")
    count_stmt = (
        select(func.count())
        .select_from(WebhookEvent)
        .where(WebhookEvent.status == "dead_letter")
    )
    if endpoint_id is not None:
        stmt = stmt.where(WebhookEvent.endpoint_id == endpoint_id)
        count_stmt = count_stmt.where(WebhookEvent.endpoint_id == endpoint_id)

    stmt = stmt.order_by(WebhookEvent.dead_lettered_at.desc()).limit(limit).offset(offset)
    events = list((await session.execute(stmt)).scalars().all())
    total = int((await session.execute(count_stmt)).scalar_one())

    return WebhookEventListResponse(
        items=[to_event_read(event) for event in events],
        total=total,
    )


@router.post(
    "/dlq/{event_id}/replay",
    response_model=DlqReplayResponse,
    operation_id="replayDeadLetterEvent",
)
async def replay_single_dlq_event(
    event_id: uuid.UUID,
    body: DlqReplayRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> DlqReplayResponse:
    """Replay a single dead-letter event back to pending."""
    request_body = body if body is not None else DlqReplayRequest()
    replayed = await replay_dead_letter_event(
        session,
        event_id,
        reset_circuit=request_body.reset_circuit,
    )
    if replayed is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dead-letter event not found.",
        )
    return DlqReplayResponse(replayed_count=1, event_ids=[replayed.id])


@router.post(
    "/dlq/replay",
    response_model=DlqReplayResponse,
    operation_id="replayDeadLetterBatch",
)
async def replay_dlq_batch(
    body: DlqBatchReplayRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> DlqReplayResponse:
    """Replay a batch of dead-letter events back to pending."""
    request_body = body if body is not None else DlqBatchReplayRequest()
    replayed_events = await replay_dead_letter_batch(
        session,
        endpoint_id=request_body.endpoint_id,
        event_ids=request_body.event_ids,
        limit=request_body.limit,
        reset_circuit=request_body.reset_circuit,
    )
    return DlqReplayResponse(
        replayed_count=len(replayed_events),
        event_ids=[event.id for event in replayed_events],
    )
