"""Endpoint management and secret rotation schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CircuitState = Literal["closed", "open", "half_open"]


class EndpointCreate(BaseModel):
    """Request payload to register a new webhook endpoint."""

    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    target_url: str = Field(min_length=1, max_length=2048)
    max_retries: int = Field(default=5, ge=1, le=20)
    circuit_failure_threshold: int = Field(default=5, ge=1, le=50)
    circuit_recovery_seconds: int = Field(default=60, ge=1, le=3600)


class EndpointUpdate(BaseModel):
    """Partial update payload for an existing endpoint."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    target_url: str | None = Field(default=None, min_length=1, max_length=2048)
    is_active: bool | None = None
    max_retries: int | None = Field(default=None, ge=1, le=20)
    circuit_failure_threshold: int | None = Field(default=None, ge=1, le=50)
    circuit_recovery_seconds: int | None = Field(default=None, ge=1, le=3600)


class EndpointRead(BaseModel):
    """Public endpoint representation with masked secret preview only."""

    id: uuid.UUID
    name: str
    slug: str
    target_url: str
    secret_preview: str
    has_previous_secret: bool
    previous_secret_expires_at: datetime | None
    outbound_secret_preview: str
    has_previous_outbound_secret: bool
    previous_outbound_secret_expires_at: datetime | None
    outbound_shares_inbound_secret: bool
    is_active: bool
    max_retries: int
    circuit_state: CircuitState
    consecutive_failures: int
    circuit_opened_at: datetime | None
    circuit_failure_threshold: int
    circuit_recovery_seconds: int
    created_at: datetime
    updated_at: datetime


class EndpointCreatedResponse(EndpointRead):
    """Returned once upon endpoint creation, including both raw secrets."""

    signing_secret: str
    outbound_secret: str


class EndpointListResponse(BaseModel):
    """Paginated/wrapped list of registered endpoints."""

    items: list[EndpointRead]
    total: int


class SecretRotateRequest(BaseModel):
    """Request payload for zero-downtime secret rotation."""

    grace_period_seconds: int = Field(default=3600, ge=0, le=86400)


class SecretRotateResponse(BaseModel):
    """New signing secret and previous-secret expiry timestamp."""

    endpoint_id: uuid.UUID
    signing_secret: str
    secret_preview: str
    previous_secret_expires_at: datetime | None


class OutboundSecretRotateResponse(BaseModel):
    """New outbound signing secret and previous-secret expiry timestamp."""

    endpoint_id: uuid.UUID
    outbound_secret: str
    outbound_secret_preview: str
    previous_outbound_secret_expires_at: datetime | None
