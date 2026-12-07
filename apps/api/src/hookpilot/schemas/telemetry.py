"""SLA telemetry and per-endpoint reliability schemas."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

from hookpilot.schemas.endpoint import CircuitState


class EndpointHealthSummary(BaseModel):
    """Per-endpoint SLA and reliability summary."""

    endpoint_id: uuid.UUID
    name: str
    slug: str
    target_url: str
    circuit_state: CircuitState
    consecutive_failures: int
    total_events: int
    delivered_count: int
    dead_letter_count: int
    open_drift_alerts: int
    success_rate_pct: float
    latency_p95_ms: float | None


class TelemetryOverviewResponse(BaseModel):
    """Control Plane global SLA overview."""

    total_events: int
    delivered_count: int
    pending_count: int
    retrying_count: int
    dead_letter_count: int
    success_rate_pct: float
    open_drift_alerts: int
    open_circuit_breakers: int
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    endpoints: list[EndpointHealthSummary]
