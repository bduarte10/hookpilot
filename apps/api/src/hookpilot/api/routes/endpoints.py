"""Endpoint registry, secret rotation, and circuit-breaker control routes."""

from __future__ import annotations

import hmac
import uuid
from datetime import datetime, timedelta
from typing import cast

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.db.session import get_async_session
from hookpilot.models.webhook import Endpoint
from hookpilot.schemas.endpoint import (
    CircuitState,
    EndpointCreate,
    EndpointCreatedResponse,
    EndpointListResponse,
    EndpointRead,
    EndpointUpdate,
    OutboundSecretRotateResponse,
    SecretRotateRequest,
    SecretRotateResponse,
)
from hookpilot.services.hmac_auth import (
    OUTBOUND_SECRET_PREFIX,
    generate_signing_secret,
    live_secrets,
    mask_secret,
)
from hookpilot.services.time_utils import utc_now

router = APIRouter(prefix="/endpoints", tags=["endpoints"])


def _outbound_shares_inbound_secret(endpoint: Endpoint, now: datetime) -> bool:
    inbound = live_secrets(
        endpoint.signing_secret,
        endpoint.previous_secret,
        endpoint.previous_secret_expires_at,
        now,
    )
    outbound = live_secrets(
        endpoint.outbound_secret,
        endpoint.outbound_previous_secret,
        endpoint.outbound_previous_secret_expires_at,
        now,
    )
    return any(hmac.compare_digest(out, inn) for out in outbound for inn in inbound)


def _to_endpoint_read(endpoint: Endpoint) -> EndpointRead:
    return EndpointRead(
        id=endpoint.id,
        name=endpoint.name,
        slug=endpoint.slug,
        target_url=endpoint.target_url,
        secret_preview=mask_secret(endpoint.signing_secret),
        has_previous_secret=endpoint.previous_secret is not None,
        previous_secret_expires_at=endpoint.previous_secret_expires_at,
        outbound_secret_preview=mask_secret(endpoint.outbound_secret),
        has_previous_outbound_secret=endpoint.outbound_previous_secret is not None,
        previous_outbound_secret_expires_at=endpoint.outbound_previous_secret_expires_at,
        outbound_shares_inbound_secret=_outbound_shares_inbound_secret(endpoint, utc_now()),
        is_active=endpoint.is_active,
        max_retries=endpoint.max_retries,
        circuit_state=cast(CircuitState, endpoint.circuit_state),
        consecutive_failures=endpoint.consecutive_failures,
        circuit_opened_at=endpoint.circuit_opened_at,
        circuit_failure_threshold=endpoint.circuit_failure_threshold,
        circuit_recovery_seconds=endpoint.circuit_recovery_seconds,
        created_at=endpoint.created_at,
        updated_at=endpoint.updated_at,
    )


@router.post(
    "",
    response_model=EndpointCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createEndpoint",
)
async def create_endpoint(
    body: EndpointCreate,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> EndpointCreatedResponse:
    """Register a new customer webhook endpoint and issue both signing secrets once."""
    secret = generate_signing_secret()
    outbound_secret = generate_signing_secret(OUTBOUND_SECRET_PREFIX)
    now = utc_now()
    endpoint = Endpoint(
        name=body.name,
        slug=body.slug,
        target_url=body.target_url,
        signing_secret=secret,
        outbound_secret=outbound_secret,
        is_active=True,
        max_retries=body.max_retries,
        circuit_state="closed",
        consecutive_failures=0,
        circuit_failure_threshold=body.circuit_failure_threshold,
        circuit_recovery_seconds=body.circuit_recovery_seconds,
        created_at=now,
        updated_at=now,
    )
    session.add(endpoint)
    try:
        await session.commit()
        await session.refresh(endpoint)
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Endpoint with slug '{body.slug}' already exists.",
        ) from exc

    base = _to_endpoint_read(endpoint)
    return EndpointCreatedResponse(
        **base.model_dump(), signing_secret=secret, outbound_secret=outbound_secret
    )


@router.get("", response_model=EndpointListResponse, operation_id="listEndpoints")
async def list_endpoints(
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> EndpointListResponse:
    """List all registered webhook endpoints with masked secret previews."""
    stmt = select(Endpoint).order_by(Endpoint.created_at.desc())
    endpoints = list((await session.execute(stmt)).scalars().all())
    items = [_to_endpoint_read(ep) for ep in endpoints]
    return EndpointListResponse(items=items, total=len(items))


@router.get("/{endpoint_id}", response_model=EndpointRead, operation_id="getEndpoint")
async def get_endpoint(
    endpoint_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> EndpointRead:
    """Retrieve a single webhook endpoint by ID."""
    endpoint = await session.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")
    return _to_endpoint_read(endpoint)


@router.patch("/{endpoint_id}", response_model=EndpointRead, operation_id="updateEndpoint")
async def update_endpoint(
    endpoint_id: uuid.UUID,
    body: EndpointUpdate,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> EndpointRead:
    """Update endpoint URL, active status, retry limit, or circuit-breaker thresholds."""
    endpoint = await session.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")

    updates = body.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(endpoint, field, value)
    endpoint.updated_at = utc_now()

    await session.commit()
    await session.refresh(endpoint)
    return _to_endpoint_read(endpoint)


@router.post(
    "/{endpoint_id}/rotate-secret",
    response_model=SecretRotateResponse,
    operation_id="rotateEndpointSecret",
)
async def rotate_endpoint_secret(
    endpoint_id: uuid.UUID,
    body: SecretRotateRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> SecretRotateResponse:
    """Rotate the inbound signing secret with an optional grace period for the old secret."""
    endpoint = await session.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")

    request_body = body if body is not None else SecretRotateRequest()
    now = utc_now()
    new_secret = generate_signing_secret()

    if request_body.grace_period_seconds > 0:
        endpoint.previous_secret = endpoint.signing_secret
        endpoint.previous_secret_expires_at = now + timedelta(
            seconds=request_body.grace_period_seconds
        )
    else:
        endpoint.previous_secret = None
        endpoint.previous_secret_expires_at = None

    endpoint.signing_secret = new_secret
    endpoint.updated_at = now
    await session.commit()
    await session.refresh(endpoint)

    return SecretRotateResponse(
        endpoint_id=endpoint.id,
        signing_secret=new_secret,
        secret_preview=mask_secret(new_secret),
        previous_secret_expires_at=endpoint.previous_secret_expires_at,
    )


@router.post(
    "/{endpoint_id}/rotate-outbound-secret",
    response_model=OutboundSecretRotateResponse,
    operation_id="rotateEndpointOutboundSecret",
)
async def rotate_endpoint_outbound_secret(
    endpoint_id: uuid.UUID,
    body: SecretRotateRequest | None = None,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> OutboundSecretRotateResponse:
    """Rotate the outbound signing secret with an optional grace period for the old secret."""
    endpoint = await session.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")

    request_body = body if body is not None else SecretRotateRequest()
    now = utc_now()
    new_secret = generate_signing_secret(OUTBOUND_SECRET_PREFIX)

    if request_body.grace_period_seconds > 0:
        endpoint.outbound_previous_secret = endpoint.outbound_secret
        endpoint.outbound_previous_secret_expires_at = now + timedelta(
            seconds=request_body.grace_period_seconds
        )
    else:
        endpoint.outbound_previous_secret = None
        endpoint.outbound_previous_secret_expires_at = None

    endpoint.outbound_secret = new_secret
    endpoint.updated_at = now
    await session.commit()
    await session.refresh(endpoint)

    return OutboundSecretRotateResponse(
        endpoint_id=endpoint.id,
        outbound_secret=new_secret,
        outbound_secret_preview=mask_secret(new_secret),
        previous_outbound_secret_expires_at=endpoint.outbound_previous_secret_expires_at,
    )


@router.post(
    "/{endpoint_id}/reset-circuit",
    response_model=EndpointRead,
    operation_id="resetEndpointCircuit",
)
async def reset_endpoint_circuit(
    endpoint_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),  # noqa: B008
) -> EndpointRead:
    """Manually close an open or half-open circuit breaker for an endpoint."""
    endpoint = await session.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint not found.")

    endpoint.circuit_state = "closed"
    endpoint.consecutive_failures = 0
    endpoint.circuit_opened_at = None
    endpoint.updated_at = utc_now()
    await session.commit()
    await session.refresh(endpoint)
    return _to_endpoint_read(endpoint)
