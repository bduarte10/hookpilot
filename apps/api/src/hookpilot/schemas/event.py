"""Webhook ingestion, event inspection, and delivery attempt schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

EventStatus = Literal["pending", "delivering", "delivered", "retrying", "dead_letter"]
AttemptOutcome = Literal["succeeded", "failed", "circuit_open", "timeout"]


class IngestResponse(BaseModel):
    """Response returned after HMAC-verified, idempotent webhook ingestion."""

    event_id: uuid.UUID
    endpoint_id: uuid.UUID
    idempotency_key: str
    status: EventStatus
    deduplicated: bool
    received_at: datetime


class DeliveryAttemptRead(BaseModel):
    """Immutable audit record of one delivery attempt."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    endpoint_id: uuid.UUID
    attempt_number: int
    outcome: AttemptOutcome
    http_status: int | None
    latency_ms: float
    response_excerpt: str | None
    error_message: str | None
    created_at: datetime


class WebhookEventRead(BaseModel):
    """Summary representation of an ingested webhook event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: uuid.UUID
    idempotency_key: str
    event_type: str
    payload: dict[str, Any]
    headers: dict[str, str]
    signature_valid: bool
    status: EventStatus
    attempt_count: int
    next_attempt_at: datetime | None
    last_error: str | None
    last_status_code: int | None
    delivered_at: datetime | None
    dead_lettered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WebhookEventDetail(WebhookEventRead):
    """Detailed webhook event including ordered delivery attempt history."""

    attempts: list[DeliveryAttemptRead]


class WebhookEventListResponse(BaseModel):
    """Filtered list of webhook events."""

    items: list[WebhookEventRead]
    total: int
