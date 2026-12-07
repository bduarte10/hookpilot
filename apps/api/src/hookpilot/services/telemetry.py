"""SLA telemetry and per-endpoint health aggregation service."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.models.webhook import (
    DeliveryAttempt,
    Endpoint,
    SchemaDriftAlert,
    WebhookEvent,
)


@dataclass(frozen=True)
class EndpointHealthRow:
    """Aggregated SLA and reliability metrics for a single endpoint."""

    endpoint_id: uuid.UUID
    name: str
    slug: str
    target_url: str
    circuit_state: str
    consecutive_failures: int
    total_events: int
    delivered_count: int
    dead_letter_count: int
    open_drift_alerts: int
    success_rate_pct: float
    latency_p95_ms: float | None


@dataclass(frozen=True)
class TelemetryOverview:
    """Global Control Plane SLA overview."""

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
    endpoints: list[EndpointHealthRow]


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


async def compute_telemetry_overview(
    session: AsyncSession,
    *,
    endpoint_id: uuid.UUID | None = None,
) -> TelemetryOverview:
    """Compute global and per-endpoint SLA metrics from events, attempts, and drift alerts."""
    ep_stmt = select(Endpoint).order_by(Endpoint.created_at.desc())
    if endpoint_id is not None:
        ep_stmt = ep_stmt.where(Endpoint.id == endpoint_id)
    endpoints = list((await session.execute(ep_stmt)).scalars().all())

    ev_stmt = select(WebhookEvent)
    if endpoint_id is not None:
        ev_stmt = ev_stmt.where(WebhookEvent.endpoint_id == endpoint_id)
    events = list((await session.execute(ev_stmt)).scalars().all())

    att_stmt = select(DeliveryAttempt).where(DeliveryAttempt.outcome != "circuit_open")
    if endpoint_id is not None:
        att_stmt = att_stmt.where(DeliveryAttempt.endpoint_id == endpoint_id)
    attempts = list((await session.execute(att_stmt)).scalars().all())

    drift_stmt = select(SchemaDriftAlert).where(SchemaDriftAlert.status == "open")
    if endpoint_id is not None:
        drift_stmt = drift_stmt.where(SchemaDriftAlert.endpoint_id == endpoint_id)
    open_drifts = list((await session.execute(drift_stmt)).scalars().all())

    total_events = len(events)
    delivered_count = sum(1 for e in events if e.status == "delivered")
    pending_count = sum(1 for e in events if e.status == "pending")
    retrying_count = sum(1 for e in events if e.status == "retrying")
    dead_letter_count = sum(1 for e in events if e.status == "dead_letter")
    terminal_count = delivered_count + dead_letter_count
    success_rate_pct = (
        round((delivered_count / terminal_count) * 100.0, 2) if terminal_count > 0 else 100.0
    )

    all_latencies = [a.latency_ms for a in attempts]
    open_circuits = sum(1 for ep in endpoints if ep.circuit_state == "open")

    endpoint_rows: list[EndpointHealthRow] = []
    for ep in endpoints:
        ep_events = [e for e in events if e.endpoint_id == ep.id]
        ep_delivered = sum(1 for e in ep_events if e.status == "delivered")
        ep_dlq = sum(1 for e in ep_events if e.status == "dead_letter")
        ep_terminal = ep_delivered + ep_dlq
        ep_rate = round((ep_delivered / ep_terminal) * 100.0, 2) if ep_terminal > 0 else 100.0
        ep_latencies = [a.latency_ms for a in attempts if a.endpoint_id == ep.id]
        ep_drifts = sum(1 for d in open_drifts if d.endpoint_id == ep.id)
        endpoint_rows.append(
            EndpointHealthRow(
                endpoint_id=ep.id,
                name=ep.name,
                slug=ep.slug,
                target_url=ep.target_url,
                circuit_state=ep.circuit_state,
                consecutive_failures=ep.consecutive_failures,
                total_events=len(ep_events),
                delivered_count=ep_delivered,
                dead_letter_count=ep_dlq,
                open_drift_alerts=ep_drifts,
                success_rate_pct=ep_rate,
                latency_p95_ms=_percentile(ep_latencies, 95.0),
            )
        )

    return TelemetryOverview(
        total_events=total_events,
        delivered_count=delivered_count,
        pending_count=pending_count,
        retrying_count=retrying_count,
        dead_letter_count=dead_letter_count,
        success_rate_pct=success_rate_pct,
        open_drift_alerts=len(open_drifts),
        open_circuit_breakers=open_circuits,
        latency_p50_ms=_percentile(all_latencies, 50.0),
        latency_p95_ms=_percentile(all_latencies, 95.0),
        endpoints=endpoint_rows,
    )
