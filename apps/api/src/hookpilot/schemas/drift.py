"""Schema drift detection and alert resolution schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

DriftChangeType = Literal["type_changed", "removed", "added"]
DriftSeverity = Literal["breaking", "additive"]
DriftAlertStatus = Literal["open", "acknowledged", "baseline_updated"]


class SchemaDiffItem(BaseModel):
    """Single structural field difference between baseline and inbound payload."""

    path: str
    change_type: DriftChangeType
    expected_type: str | None = None
    actual_type: str | None = None


class SchemaDriftAlertRead(BaseModel):
    """Persisted schema drift alert with structured field diffs."""

    id: uuid.UUID
    endpoint_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    severity: DriftSeverity
    diffs: list[SchemaDiffItem]
    status: DriftAlertStatus
    created_at: datetime
    resolved_at: datetime | None


class SchemaDriftAlertListResponse(BaseModel):
    """Filtered list of schema drift alerts."""

    items: list[SchemaDriftAlertRead]
    total: int
