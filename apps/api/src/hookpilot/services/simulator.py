"""Built-in chaotic client simulator exercising real HMAC, idempotency, and delivery paths."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.models.webhook import Endpoint
from hookpilot.services.delivery import (
    DeliveryBatchSummary,
    DeliveryTransport,
    process_due_deliveries,
)
from hookpilot.services.hmac_auth import compute_signature, verify_signature
from hookpilot.services.ingest import ingest_webhook_event
from hookpilot.services.time_utils import utc_now

ChaosScenario = Literal[
    "valid",
    "duplicate",
    "bad_signature",
    "stale_timestamp",
    "schema_mutated",
]


@dataclass(frozen=True)
class SimulationScenarioResult:
    """Observed result for one simulated chaotic webhook scenario."""

    scenario: ChaosScenario
    accepted: bool
    deduplicated: bool
    http_status: int
    event_id: uuid.UUID | None
    detail: str


@dataclass(frozen=True)
class SimulationRunResult:
    """Aggregate result of executing chaos scenarios against an endpoint."""

    endpoint_id: uuid.UUID
    endpoint_slug: str
    results: list[SimulationScenarioResult]
    delivery_summary: DeliveryBatchSummary | None


async def run_chaos_simulation(
    session: AsyncSession,
    *,
    endpoint: Endpoint,
    scenarios: list[ChaosScenario],
    process_immediately: bool = True,
    tolerance_seconds: int = 300,
    transport: DeliveryTransport | None = None,
) -> SimulationRunResult:
    """Execute chaotic webhook scenarios through real HMAC + idempotent ingestion."""
    endpoint_id = endpoint.id
    endpoint_slug = endpoint.slug
    active_secret = endpoint.signing_secret
    previous_secret = endpoint.previous_secret
    previous_secret_expires_at = endpoint.previous_secret_expires_at

    run_id = uuid.uuid4().hex[:8]
    now = utc_now()
    outcomes: list[SimulationScenarioResult] = []
    duplicate_key = f"sim-dup-{run_id}"

    for index, scenario in enumerate(scenarios):
        ts = int(now.timestamp())
        idempotency_key = f"sim-{scenario}-{run_id}-{index}"
        event_type = "invoice.paid"
        payload: dict[str, Any] = {
            "id": f"evt_{run_id}_{index}",
            "type": event_type,
            "customer_id": "cus_acme_001",
            "amount_cents": 4900,
            "currency": "USD",
            "metadata": {"source": "chaos-simulator", "scenario": scenario},
        }

        if scenario == "duplicate":
            idempotency_key = duplicate_key
        elif scenario == "schema_mutated":
            event_type = "invoice.paid"
            payload["amount_cents"] = "49.00"
            payload["unexpected_nested"] = {"drift": True, "legacy_code": 91}
        elif scenario == "stale_timestamp":
            ts = int((now - timedelta(seconds=tolerance_seconds + 120)).timestamp())

        raw_body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        signature = compute_signature(active_secret, ts, raw_body)
        if scenario == "bad_signature":
            signature = "v1=" + ("0" * 64)

        verification = verify_signature(
            raw_body=raw_body,
            signature_header=signature,
            timestamp_header=str(ts),
            active_secret=active_secret,
            previous_secret=previous_secret,
            previous_secret_expires_at=previous_secret_expires_at,
            tolerance_seconds=tolerance_seconds,
            now=now,
        )

        if not verification.valid:
            outcomes.append(
                SimulationScenarioResult(
                    scenario=scenario,
                    accepted=False,
                    deduplicated=False,
                    http_status=401,
                    event_id=None,
                    detail=verification.reason or "Rejected by HMAC verification",
                )
            )
            continue

        if scenario == "duplicate":
            first_event, first_dup = await ingest_webhook_event(
                session,
                endpoint_id=endpoint_id,
                payload=payload,
                headers={
                    "x-hookpilot-timestamp": str(ts),
                    "x-hookpilot-signature": signature,
                    "x-idempotency-key": idempotency_key,
                },
                idempotency_key=idempotency_key,
                event_type=event_type,
                now=now,
            )
            first_event_id = first_event.id
            second_event, second_dup = await ingest_webhook_event(
                session,
                endpoint_id=endpoint_id,
                payload=payload,
                headers={
                    "x-hookpilot-timestamp": str(ts),
                    "x-hookpilot-signature": signature,
                    "x-idempotency-key": idempotency_key,
                },
                idempotency_key=idempotency_key,
                event_type=event_type,
                now=now,
            )
            second_event_id = second_event.id
            outcomes.append(
                SimulationScenarioResult(
                    scenario=scenario,
                    accepted=True,
                    deduplicated=second_dup and not first_dup,
                    http_status=200 if second_dup else 202,
                    event_id=second_event_id if second_event_id == first_event_id else None,
                    detail=(
                        "Sent twice with identical X-Idempotency-Key; "
                        f"deduplicated={second_dup}"
                    ),
                )
            )
            continue

        event, deduplicated = await ingest_webhook_event(
            session,
            endpoint_id=endpoint_id,
            payload=payload,
            headers={
                "x-hookpilot-timestamp": str(ts),
                "x-hookpilot-signature": signature,
                "x-idempotency-key": idempotency_key,
            },
            idempotency_key=idempotency_key,
            event_type=event_type,
            now=now,
        )
        outcomes.append(
            SimulationScenarioResult(
                scenario=scenario,
                accepted=True,
                deduplicated=deduplicated,
                http_status=200 if deduplicated else 202,
                event_id=event.id,
                detail=f"Ingested as {event.status} (idempotency_key={idempotency_key})",
            )
        )

    delivery_summary: DeliveryBatchSummary | None = None
    if process_immediately:
        delivery_summary = await process_due_deliveries(
            session,
            transport=transport,
            limit=50,
            now=now,
        )

    return SimulationRunResult(
        endpoint_id=endpoint_id,
        endpoint_slug=endpoint_slug,
        results=outcomes,
        delivery_summary=delivery_summary,
    )
