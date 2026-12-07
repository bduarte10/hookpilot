"""Delivery processing and Dead Letter Queue (DLQ) replay schemas."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class DeliveryProcessRequest(BaseModel):
    """Request parameters to trigger a bounded delivery worker batch."""

    limit: int = Field(default=50, ge=1, le=200)


class DeliveryProcessResponse(BaseModel):
    """Summary counts from processing due webhook deliveries."""

    processed: int
    delivered: int
    retrying: int
    dead_lettered: int
    skipped_circuit_open: int


class DlqReplayRequest(BaseModel):
    """Options when replaying a single dead-letter event."""

    reset_circuit: bool = False


class DlqBatchReplayRequest(BaseModel):
    """Filter and options for batch DLQ replay."""

    endpoint_id: uuid.UUID | None = None
    event_ids: list[uuid.UUID] | None = None
    limit: int = Field(default=50, ge=1, le=200)
    reset_circuit: bool = False


class DlqReplayResponse(BaseModel):
    """Count and IDs of dead-letter events queued back to pending."""

    replayed_count: int
    event_ids: list[uuid.UUID]
