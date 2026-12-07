"""Deterministic JSON Schema inference and structural schema drift detection."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.models.webhook import EndpointSchemaBaseline, SchemaDriftAlert, WebhookEvent
from hookpilot.services.time_utils import as_utc, utc_now


def _json_type_name(value: Any) -> str:
    """Classify a Python JSON value into a canonical JSON Schema type name."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def infer_json_schema(value: Any) -> dict[str, Any]:
    """Recursively infer a deterministic JSON Schema structure from a JSON value."""
    kind = _json_type_name(value)
    if kind == "object":
        props: dict[str, Any] = {}
        for key in sorted(value.keys()):
            props[str(key)] = infer_json_schema(value[key])
        return {
            "type": "object",
            "properties": props,
            "required": sorted(str(k) for k in value),
        }
    if kind == "array":
        if value:
            return {"type": "array", "items": infer_json_schema(value[0])}
        return {"type": "array"}
    return {"type": kind}


def diff_schema_against_payload(
    baseline_schema: dict[str, Any],
    payload: Any,
    prefix: str = "",
) -> list[dict[str, str | None]]:
    """Compute sorted structural diffs between a baseline schema and a new payload."""
    diffs: list[dict[str, str | None]] = []
    expected_type = str(baseline_schema.get("type", "unknown"))
    actual_type = _json_type_name(payload)

    if expected_type != actual_type and not (
        expected_type == "number" and actual_type == "integer"
    ):
        diffs.append(
            {
                "path": prefix or "$",
                "change_type": "type_changed",
                "expected_type": expected_type,
                "actual_type": actual_type,
            }
        )
        return diffs

    if expected_type == "object" and isinstance(payload, dict):
        baseline_props: dict[str, Any] = baseline_schema.get("properties", {})
        for key in sorted(baseline_props.keys()):
            child_path = f"{prefix}.{key}" if prefix else key
            if key not in payload:
                diffs.append(
                    {
                        "path": child_path,
                        "change_type": "removed",
                        "expected_type": str(baseline_props[key].get("type", "unknown")),
                        "actual_type": None,
                    }
                )
            else:
                diffs.extend(
                    diff_schema_against_payload(baseline_props[key], payload[key], child_path)
                )

        for key in sorted(payload.keys()):
            if key not in baseline_props:
                child_path = f"{prefix}.{key}" if prefix else key
                diffs.append(
                    {
                        "path": child_path,
                        "change_type": "added",
                        "expected_type": None,
                        "actual_type": _json_type_name(payload[key]),
                    }
                )

    elif expected_type == "array" and isinstance(payload, list) and payload:
        items_schema = baseline_schema.get("items")
        if isinstance(items_schema, dict):
            child_path = f"{prefix}[]" if prefix else "$[]"
            diffs.extend(diff_schema_against_payload(items_schema, payload[0], child_path))

    return sorted(diffs, key=lambda item: (item["path"] or "", item["change_type"] or ""))


async def evaluate_and_record_drift(
    session: AsyncSession,
    *,
    endpoint_id: uuid.UUID,
    event_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
    now: datetime | None = None,
) -> SchemaDriftAlert | None:
    """Create baseline on first event or persist a SchemaDriftAlert when drift is found."""
    current_time = as_utc(now) if now is not None else utc_now()
    stmt = select(EndpointSchemaBaseline).where(
        EndpointSchemaBaseline.endpoint_id == endpoint_id,
        EndpointSchemaBaseline.event_type == event_type,
    )
    baseline = (await session.execute(stmt)).scalar_one_or_none()

    if baseline is None:
        inferred = infer_json_schema(payload)
        new_baseline = EndpointSchemaBaseline(
            endpoint_id=endpoint_id,
            event_type=event_type,
            inferred_schema=inferred,
            sample_count=1,
            created_at=current_time,
            updated_at=current_time,
        )
        session.add(new_baseline)
        try:
            await session.commit()
            return None
        except IntegrityError:
            await session.rollback()
            baseline = (await session.execute(stmt)).scalar_one()

    diffs = diff_schema_against_payload(baseline.inferred_schema, payload)
    baseline.sample_count += 1
    baseline.updated_at = current_time

    if not diffs:
        await session.commit()
        return None

    has_breaking = any(item["change_type"] in {"type_changed", "removed"} for item in diffs)
    alert = SchemaDriftAlert(
        endpoint_id=endpoint_id,
        event_id=event_id,
        event_type=event_type,
        severity="breaking" if has_breaking else "additive",
        diffs=diffs,
        status="open",
        created_at=current_time,
    )
    session.add(alert)
    await session.commit()
    await session.refresh(alert)
    return alert


async def acknowledge_drift_alert(
    session: AsyncSession,
    alert_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> SchemaDriftAlert | None:
    """Mark an open drift alert as acknowledged by a human operator."""
    alert = await session.get(SchemaDriftAlert, alert_id)
    if alert is None:
        return None
    current_time = as_utc(now) if now is not None else utc_now()
    alert.status = "acknowledged"
    alert.resolved_at = current_time
    await session.commit()
    await session.refresh(alert)
    return alert


async def accept_drift_as_baseline(
    session: AsyncSession,
    alert_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> SchemaDriftAlert | None:
    """Promote the alerting event's schema to the endpoint baseline and resolve the alert."""
    alert = await session.get(SchemaDriftAlert, alert_id)
    if alert is None:
        return None

    event = await session.get(WebhookEvent, alert.event_id)
    if event is None:
        return None

    current_time = as_utc(now) if now is not None else utc_now()
    new_schema = infer_json_schema(event.payload)

    stmt = select(EndpointSchemaBaseline).where(
        EndpointSchemaBaseline.endpoint_id == alert.endpoint_id,
        EndpointSchemaBaseline.event_type == alert.event_type,
    )
    baseline = (await session.execute(stmt)).scalar_one_or_none()
    if baseline is None:
        session.add(
            EndpointSchemaBaseline(
                endpoint_id=alert.endpoint_id,
                event_type=alert.event_type,
                inferred_schema=new_schema,
                sample_count=1,
                created_at=current_time,
                updated_at=current_time,
            )
        )
    else:
        baseline.inferred_schema = new_schema
        baseline.updated_at = current_time

    alert.status = "baseline_updated"
    alert.resolved_at = current_time
    await session.commit()
    await session.refresh(alert)
    return alert
