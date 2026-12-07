"""Built-in chaotic client simulator schemas."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from hookpilot.schemas.dlq import DeliveryProcessResponse

ChaosScenario = Literal[
    "valid",
    "duplicate",
    "bad_signature",
    "stale_timestamp",
    "schema_mutated",
]


def _default_scenarios() -> list[ChaosScenario]:
    return [
        "valid",
        "duplicate",
        "bad_signature",
        "stale_timestamp",
        "schema_mutated",
    ]


class SimulationRequest(BaseModel):
    """Request to run a set of chaotic webhook scenarios against an endpoint."""

    endpoint_id: uuid.UUID | None = None
    scenarios: list[ChaosScenario] = Field(
        default_factory=_default_scenarios,
        min_length=1,
    )
    process_immediately: bool = True


class SimulationScenarioOutcome(BaseModel):
    """Outcome of a single chaotic simulation scenario."""

    scenario: ChaosScenario
    accepted: bool
    deduplicated: bool
    http_status: int
    event_id: uuid.UUID | None
    detail: str


class SimulationResponse(BaseModel):
    """Aggregate report of a chaos simulation run."""

    endpoint_id: uuid.UUID
    endpoint_slug: str
    outcomes: list[SimulationScenarioOutcome]
    delivery_summary: DeliveryProcessResponse | None
