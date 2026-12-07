"""Schema drift alert inspection and Human-in-the-Loop resolution routes."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import SchemaDriftAlert
from hookpilot.schemas.drift import (
    DriftAlertStatus,
    DriftChangeType,
    DriftSeverity,
    SchemaDiffItem,
    SchemaDriftAlertListResponse,
    SchemaDriftAlertRead,
)
from hookpilot.services.schema_drift import (
    accept_drift_as_baseline,
    acknowledge_drift_alert,
)

router = APIRouter(prefix="/drift", tags=["drift"])


def _to_alert_read(alert: SchemaDriftAlert) -> SchemaDriftAlertRead:
    diffs = [
        SchemaDiffItem(
            path=str(item.get("path", "")),
            change_type=cast(DriftChangeType, str(item.get("change_type", "added"))),
            expected_type=str(item["expected_type"]) if item.get("expected_type") else None,
            actual_type=str(item["actual_type"]) if item.get("actual_type") else None,
        )
        for item in alert.diffs
    ]
    return SchemaDriftAlertRead(
        id=alert.id,
        endpoint_id=alert.endpoint_id,
        event_id=alert.event_id,
        event_type=alert.event_type,
        severity=cast(DriftSeverity, alert.severity),
        diffs=diffs,
        status=cast(DriftAlertStatus, alert.status),
        created_at=alert.created_at,
        resolved_at=alert.resolved_at,
    )


@router.get("/alerts", response_model=SchemaDriftAlertListResponse, operation_id="listDriftAlerts")
async def list_drift_alerts(
    endpoint_id: uuid.UUID | None = None,
    status_filter: Annotated[DriftAlertStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> SchemaDriftAlertListResponse:
    """List schema drift alerts with optional endpoint and status filters."""
    stmt = select(SchemaDriftAlert)
    count_stmt = select(func.count()).select_from(SchemaDriftAlert)
    if endpoint_id is not None:
        stmt = stmt.where(SchemaDriftAlert.endpoint_id == endpoint_id)
        count_stmt = count_stmt.where(SchemaDriftAlert.endpoint_id == endpoint_id)
    if status_filter is not None:
        stmt = stmt.where(SchemaDriftAlert.status == status_filter)
        count_stmt = count_stmt.where(SchemaDriftAlert.status == status_filter)

    stmt = stmt.order_by(SchemaDriftAlert.created_at.desc()).limit(limit).offset(offset)
    alerts = list((await session.execute(stmt)).scalars().all())
    total = int((await session.execute(count_stmt)).scalar_one())

    return SchemaDriftAlertListResponse(
        items=[_to_alert_read(alert) for alert in alerts],
        total=total,
    )


@router.post(
    "/alerts/{alert_id}/acknowledge",
    response_model=SchemaDriftAlertRead,
    operation_id="acknowledgeDriftAlert",
)
async def acknowledge_alert(
    alert_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> SchemaDriftAlertRead:
    """Acknowledge a schema drift alert without changing the baseline schema."""
    alert = await acknowledge_drift_alert(session, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Schema drift alert not found.",
        )
    return _to_alert_read(alert)


@router.post(
    "/alerts/{alert_id}/accept-baseline",
    response_model=SchemaDriftAlertRead,
    operation_id="acceptDriftBaseline",
)
async def accept_baseline(
    alert_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> SchemaDriftAlertRead:
    """Promote the alerting payload's schema to be the new endpoint baseline."""
    alert = await accept_drift_as_baseline(session, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Schema drift alert or source event not found.",
        )
    return _to_alert_read(alert)
