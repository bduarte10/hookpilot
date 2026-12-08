"""Chaotic client webhook simulation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.config import Settings, get_settings
from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import Endpoint
from hookpilot.schemas.dlq import DeliveryProcessResponse
from hookpilot.schemas.simulator import (
    SimulationRequest,
    SimulationResponse,
    SimulationScenarioOutcome,
)
from hookpilot.services.hmac_auth import OUTBOUND_SECRET_PREFIX, generate_signing_secret
from hookpilot.services.simulator import run_chaos_simulation
from hookpilot.services.time_utils import utc_now

router = APIRouter(prefix="/simulator", tags=["simulator"])


async def _get_or_create_demo_endpoint(session: AsyncSession) -> Endpoint:
    stmt = select(Endpoint).where(Endpoint.slug == "chaos-demo")
    endpoint = (await session.execute(stmt)).scalar_one_or_none()
    if endpoint is not None:
        return endpoint

    now = utc_now()
    endpoint = Endpoint(
        name="Chaos Demo Simulator",
        slug="chaos-demo",
        target_url="sim://ok",
        signing_secret=generate_signing_secret(),
        outbound_secret=generate_signing_secret(OUTBOUND_SECRET_PREFIX),
        is_active=True,
        max_retries=5,
        circuit_state="closed",
        consecutive_failures=0,
        circuit_failure_threshold=5,
        circuit_recovery_seconds=60,
        created_at=now,
        updated_at=now,
    )
    session.add(endpoint)
    try:
        await session.commit()
        await session.refresh(endpoint)
        return endpoint
    except IntegrityError:
        await session.rollback()
        return (await session.execute(stmt)).scalar_one()


@router.post("/run", response_model=SimulationResponse, operation_id="runChaosSimulation")
async def run_simulation(
    body: SimulationRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> SimulationResponse:
    """Run chaotic webhook scenarios through real HMAC verification and idempotent ingestion."""
    request_body = body if body is not None else SimulationRequest()
    if request_body.endpoint_id is not None:
        endpoint = await session.get(Endpoint, request_body.endpoint_id)
        if endpoint is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target endpoint for simulation not found.",
            )
    else:
        endpoint = await _get_or_create_demo_endpoint(session)

    run_result = await run_chaos_simulation(
        session,
        endpoint=endpoint,
        scenarios=request_body.scenarios,
        process_immediately=request_body.process_immediately,
        tolerance_seconds=settings.hmac_tolerance_seconds,
    )

    delivery_summary: DeliveryProcessResponse | None = None
    if run_result.delivery_summary is not None:
        summary = run_result.delivery_summary
        delivery_summary = DeliveryProcessResponse(
            processed=summary.processed,
            delivered=summary.delivered,
            retrying=summary.retrying,
            dead_lettered=summary.dead_lettered,
            skipped_circuit_open=summary.skipped_circuit_open,
        )

    return SimulationResponse(
        endpoint_id=run_result.endpoint_id,
        endpoint_slug=run_result.endpoint_slug,
        outcomes=[
            SimulationScenarioOutcome(
                scenario=item.scenario,
                accepted=item.accepted,
                deduplicated=item.deduplicated,
                http_status=item.http_status,
                event_id=item.event_id,
                detail=item.detail,
            )
            for item in run_result.results
        ],
        delivery_summary=delivery_summary,
    )
