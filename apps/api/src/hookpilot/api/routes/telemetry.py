"""SLA telemetry overview route."""

from __future__ import annotations

import uuid
from typing import cast

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.db.session import get_async_session
from hookpilot.schemas.endpoint import CircuitState
from hookpilot.schemas.telemetry import EndpointHealthSummary, TelemetryOverviewResponse
from hookpilot.services.telemetry import compute_telemetry_overview

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.get(
    "/overview",
    response_model=TelemetryOverviewResponse,
    operation_id="getTelemetryOverview",
)
async def get_telemetry_overview(
    endpoint_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> TelemetryOverviewResponse:
    """Return aggregated SLA metrics, p50/p95 latency, and per-endpoint health."""
    overview = await compute_telemetry_overview(session, endpoint_id=endpoint_id)
    return TelemetryOverviewResponse(
        total_events=overview.total_events,
        delivered_count=overview.delivered_count,
        pending_count=overview.pending_count,
        retrying_count=overview.retrying_count,
        dead_letter_count=overview.dead_letter_count,
        success_rate_pct=overview.success_rate_pct,
        open_drift_alerts=overview.open_drift_alerts,
        open_circuit_breakers=overview.open_circuit_breakers,
        latency_p50_ms=overview.latency_p50_ms,
        latency_p95_ms=overview.latency_p95_ms,
        endpoints=[
            EndpointHealthSummary(
                endpoint_id=row.endpoint_id,
                name=row.name,
                slug=row.slug,
                target_url=row.target_url,
                circuit_state=cast(CircuitState, row.circuit_state),
                consecutive_failures=row.consecutive_failures,
                total_events=row.total_events,
                delivered_count=row.delivered_count,
                dead_letter_count=row.dead_letter_count,
                open_drift_alerts=row.open_drift_alerts,
                success_rate_pct=row.success_rate_pct,
                latency_p95_ms=row.latency_p95_ms,
            )
            for row in overview.endpoints
        ],
    )
