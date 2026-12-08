"""Verification oracles for spec 0004: independent inbound and outbound signing secrets."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hookpilot.models.webhook import Endpoint
from hookpilot.services.delivery import DeliveryResult, process_due_deliveries
from hookpilot.services.hmac_auth import compute_signature, verify_signature

SessionFactory = async_sessionmaker[AsyncSession]


class _CaptureTransport:
    def __init__(self) -> None:
        self.sent: list[tuple[bytes, dict[str, str]]] = []

    async def send(
        self,
        *,
        url: str,
        raw_body: bytes,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> DeliveryResult:
        self.sent.append((raw_body, headers))
        return DeliveryResult(succeeded=True, outcome="succeeded", http_status=200, latency_ms=1.0)


async def _create_endpoint(client: httpx.AsyncClient) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/endpoints",
        json={"name": "Split", "slug": "split-ep", "target_url": "https://example.invalid/hook"},
    )
    assert resp.status_code == 201
    created: dict[str, Any] = resp.json()
    return created


async def _ingest(client: httpx.AsyncClient, secret: str) -> httpx.Response:
    body = json.dumps({"type": "order.created"}).encode("utf-8")
    ts = int(datetime.now(UTC).timestamp())
    return await client.post(
        "/api/v1/ingest/split-ep",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-HookPilot-Timestamp": str(ts),
            "X-HookPilot-Signature": compute_signature(secret, ts, body),
            "X-Idempotency-Key": uuid.uuid4().hex,
        },
    )


async def _deliver(
    client: httpx.AsyncClient,
    factory: SessionFactory,
    inbound_secret: str,
    *,
    delay: timedelta = timedelta(seconds=1),
) -> tuple[bytes, dict[str, str]]:
    assert (await _ingest(client, inbound_secret)).status_code == 202
    transport = _CaptureTransport()
    async with factory() as session:
        await process_due_deliveries(session, transport=transport, now=datetime.now(UTC) + delay)
    assert len(transport.sent) == 1
    return transport.sent[0]


def _expected_signatures(body: bytes, headers: dict[str, str], *secrets: str) -> str:
    ts = int(headers["X-HookPilot-Timestamp"])
    return " ".join(compute_signature(secret, ts, body) for secret in secrets)


async def test_create_returns_two_independent_secrets_once(
    async_client: httpx.AsyncClient,
) -> None:
    created = await _create_endpoint(async_client)
    assert created["signing_secret"].startswith("whsec_")
    assert created["outbound_secret"].startswith("whout_")
    assert created["signing_secret"] != created["outbound_secret"]

    read = await async_client.get(f"/api/v1/endpoints/{created['id']}")
    assert created["signing_secret"] not in read.text
    assert created["outbound_secret"] not in read.text
    assert read.json()["outbound_shares_inbound_secret"] is False
    assert read.json()["has_previous_outbound_secret"] is False


async def test_outbound_signature_verifies_only_with_outbound_secret(
    async_client: httpx.AsyncClient, db_session_factory: SessionFactory
) -> None:
    created = await _create_endpoint(async_client)
    body, headers = await _deliver(async_client, db_session_factory, created["signing_secret"])

    def valid_with(secret: str) -> bool:
        return verify_signature(
            raw_body=body,
            signature_header=headers["X-HookPilot-Signature"],
            timestamp_header=headers["X-HookPilot-Timestamp"],
            active_secret=secret,
        ).valid

    assert valid_with(created["signing_secret"]) is False
    assert valid_with(created["outbound_secret"]) is True


async def test_ingest_rejects_signature_made_with_outbound_secret(
    async_client: httpx.AsyncClient,
) -> None:
    created = await _create_endpoint(async_client)
    resp = await _ingest(async_client, created["outbound_secret"])
    assert resp.status_code == 401


async def test_outbound_rotation_with_grace_signs_with_both_until_expiry(
    async_client: httpx.AsyncClient, db_session_factory: SessionFactory
) -> None:
    created = await _create_endpoint(async_client)
    rotated = (
        await async_client.post(
            f"/api/v1/endpoints/{created['id']}/rotate-outbound-secret",
            json={"grace_period_seconds": 3600},
        )
    ).json()
    old, new = created["outbound_secret"], rotated["outbound_secret"]
    assert new.startswith("whout_")
    assert new != old
    assert rotated["previous_outbound_secret_expires_at"] is not None

    body, headers = await _deliver(async_client, db_session_factory, created["signing_secret"])
    assert headers["X-HookPilot-Signature"] == _expected_signatures(body, headers, new, old)

    body, headers = await _deliver(
        async_client, db_session_factory, created["signing_secret"], delay=timedelta(hours=2)
    )
    assert headers["X-HookPilot-Signature"] == _expected_signatures(body, headers, new)


async def test_outbound_rotation_without_grace_drops_previous_secret(
    async_client: httpx.AsyncClient, db_session_factory: SessionFactory
) -> None:
    created = await _create_endpoint(async_client)
    url = f"/api/v1/endpoints/{created['id']}/rotate-outbound-secret"
    await async_client.post(url, json={"grace_period_seconds": 3600})
    rotated = (await async_client.post(url, json={"grace_period_seconds": 0})).json()
    assert rotated["previous_outbound_secret_expires_at"] is None

    read = (await async_client.get(f"/api/v1/endpoints/{created['id']}")).json()
    assert read["has_previous_outbound_secret"] is False

    body, headers = await _deliver(async_client, db_session_factory, created["signing_secret"])
    assert headers["X-HookPilot-Signature"] == _expected_signatures(
        body, headers, rotated["outbound_secret"]
    )


@pytest.mark.parametrize(
    ("route", "untouched"),
    [
        (
            "rotate-secret",
            ("outbound_secret", "outbound_previous_secret", "outbound_previous_secret_expires_at"),
        ),
        (
            "rotate-outbound-secret",
            ("signing_secret", "previous_secret", "previous_secret_expires_at"),
        ),
    ],
)
async def test_rotations_leave_the_other_direction_unchanged(
    async_client: httpx.AsyncClient,
    db_session_factory: SessionFactory,
    route: str,
    untouched: tuple[str, ...],
) -> None:
    created = await _create_endpoint(async_client)
    base = f"/api/v1/endpoints/{created['id']}"
    # Give both directions a previous secret so the comparison is not between NULLs.
    await async_client.post(f"{base}/rotate-secret")
    await async_client.post(f"{base}/rotate-outbound-secret")

    async def columns() -> list[object]:
        async with db_session_factory() as session:
            endpoint = await session.get(Endpoint, uuid.UUID(created["id"]))
            return [getattr(endpoint, name) for name in untouched]

    before = await columns()
    assert (await async_client.post(f"{base}/{route}")).status_code == 200
    assert await columns() == before


async def test_rotate_outbound_secret_unknown_endpoint_returns_404(
    async_client: httpx.AsyncClient,
) -> None:
    resp = await async_client.post(f"/api/v1/endpoints/{uuid.uuid4()}/rotate-outbound-secret")
    assert resp.status_code == 404
