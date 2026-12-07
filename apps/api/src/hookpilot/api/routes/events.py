"""Webhook event inspection routes."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import DeliveryAttempt, WebhookEvent
from hookpilot.schemas.event import (
    AttemptOutcome,
    DeliveryAttemptRead,
    EventStatus,
    WebhookEventDetail,
    WebhookEventListResponse,
    WebhookEventRead,
)

router = APIRouter(prefix="/events", tags=["events"])


def to_event_read(event: WebhookEvent) -> WebhookEventRead:
    """Convert ORM WebhookEvent into typed Pydantic read model."""
    return WebhookEventRead(
        id=event.id,
        endpoint_id=event.endpoint_id,
        idempotency_key=event.idempotency_key,
        event_type=event.event_type,
        payload=event.payload,
        headers=event.headers,
        signature_valid=event.signature_valid,
        status=cast(EventStatus, event.status),
        attempt_count=event.attempt_count,
        next_attempt_at=event.next_attempt_at,
        last_error=event.last_error,
        last_status_code=event.last_status_code,
        delivered_at=event.delivered_at,
        dead_lettered_at=event.dead_lettered_at,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


def _to_attempt_read(attempt: DeliveryAttempt) -> DeliveryAttemptRead:
    return DeliveryAttemptRead(
        id=attempt.id,
        event_id=attempt.event_id,
        endpoint_id=attempt.endpoint_id,
        attempt_number=attempt.attempt_number,
        outcome=cast(AttemptOutcome, attempt.outcome),
        http_status=attempt.http_status,
        latency_ms=attempt.latency_ms,
        response_excerpt=attempt.response_excerpt,
        error_message=attempt.error_message,
        created_at=attempt.created_at,
    )


@router.get("", response_model=WebhookEventListResponse, operation_id="listEvents")
async def list_events(
    endpoint_id: uuid.UUID | None = None,
    status_filter: Annotated[EventStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> WebhookEventListResponse:
    """List ingested webhook events with optional endpoint and status filters."""
    stmt = select(WebhookEvent)
    count_stmt = select(func.count()).select_from(WebhookEvent)

    if endpoint_id is not None:
        stmt = stmt.where(WebhookEvent.endpoint_id == endpoint_id)
        count_stmt = count_stmt.where(WebhookEvent.endpoint_id == endpoint_id)
    if status_filter is not None:
        stmt = stmt.where(WebhookEvent.status == status_filter)
        count_stmt = count_stmt.where(WebhookEvent.status == status_filter)

    stmt = stmt.order_by(WebhookEvent.created_at.desc()).limit(limit).offset(offset)
    events = list((await session.execute(stmt)).scalars().all())
    total = int((await session.execute(count_stmt)).scalar_one())

    return WebhookEventListResponse(
        items=[to_event_read(event) for event in events],
        total=total,
    )


@router.get("/{event_id}", response_model=WebhookEventDetail, operation_id="getEvent")
async def get_event(
    event_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> WebhookEventDetail:
    """Retrieve a single webhook event along with its ordered delivery attempt history."""
    stmt = (
        select(WebhookEvent)
        .options(selectinload(WebhookEvent.attempts))
        .where(WebhookEvent.id == event_id)
    )
    event = (await session.execute(stmt)).scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook event not found.",
        )

    base = to_event_read(event)
    return WebhookEventDetail(
        **base.model_dump(),
        attempts=[_to_attempt_read(attempt) for attempt in event.attempts],
    )
