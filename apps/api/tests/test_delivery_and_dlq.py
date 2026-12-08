"""Tests for exponential backoff, delivery processing, circuit breaker, and DLQ replay."""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from hookpilot.models.webhook import Endpoint, WebhookEvent
from hookpilot.services.backoff import compute_retry_delay_seconds
from hookpilot.services.delivery import DeliveryResult, process_due_deliveries
from hookpilot.services.hmac_auth import compute_signature, verify_signature


def test_exponential_backoff_is_bounded_with_jitter() -> None:
    """Retry backoff grows exponentially up to max_seconds and respects jitter bounds."""
    rng = random.Random(42)
    delays = [
        compute_retry_delay_seconds(attempt, base_seconds=1.0, max_seconds=60.0, rng=rng)
        for attempt in range(1, 11)
    ]
    assert 0.75 <= delays[0] <= 1.25
    assert 1.5 <= delays[1] <= 2.5
    assert 3.0 <= delays[2] <= 5.0
    for delay in delays:
        assert 0.1 <= delay <= 60.0
    assert delays[-1] >= 45.0


async def _ingest_one(
    client: httpx.AsyncClient,
    *,
    slug: str,
    secret: str,
    idem_key: str,
) -> str:
    now = datetime.now(UTC)
    ts = int(now.timestamp())
    body = json.dumps({"type": "customer.updated", "key": idem_key}).encode("utf-8")
    sig = compute_signature(secret, ts, body)
    resp = await client.post(
        f"/api/v1/ingest/{slug}",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-HookPilot-Timestamp": str(ts),
            "X-HookPilot-Signature": sig,
            "X-Idempotency-Key": idem_key,
        },
    )
    assert resp.status_code == 202
    return str(resp.json()["event_id"])


async def test_successful_delivery_records_attempt(async_client: httpx.AsyncClient) -> None:
    """Processing a due event against sim://ok delivers it and logs a succeeded attempt."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={"name": "Sim OK", "slug": "sim-ok-ep", "target_url": "sim://ok"},
    )
    ep = ep_resp.json()
    event_id = await _ingest_one(
        async_client, slug="sim-ok-ep", secret=ep["signing_secret"], idem_key="ok-1"
    )

    proc_resp = await async_client.post("/api/v1/deliveries/process", json={"limit": 10})
    assert proc_resp.status_code == 200
    summary = proc_resp.json()
    assert summary["processed"] == 1
    assert summary["delivered"] == 1

    detail_resp = await async_client.get(f"/api/v1/events/{event_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "delivered"
    assert detail["attempt_count"] == 1
    assert detail["last_status_code"] == 200
    assert len(detail["attempts"]) == 1
    assert detail["attempts"][0]["outcome"] == "succeeded"


async def test_failures_move_event_to_dlq_and_replay_recovers(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Exhausting max_retries moves event to dead_letter; replay + fix delivers it."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={
            "name": "Flaky Downstream",
            "slug": "fail-dlq-ep",
            "target_url": "sim://fail-500",
            "max_retries": 3,
            "circuit_failure_threshold": 10,
        },
    )
    ep = ep_resp.json()
    event_id = await _ingest_one(
        async_client, slug="fail-dlq-ep", secret=ep["signing_secret"], idem_key="dlq-1"
    )

    # Simulate 3 delivery attempts advancing simulated clock past backoff
    base_now = datetime.now(UTC)
    for step in range(3):
        async with db_session_factory() as session:
            summary = await process_due_deliveries(
                session, now=base_now + timedelta(minutes=step * 10)
            )
        assert summary.processed == 1

    dlq_resp = await async_client.get("/api/v1/dlq")
    assert dlq_resp.status_code == 200
    dlq = dlq_resp.json()
    assert dlq["total"] == 1
    assert dlq["items"][0]["id"] == event_id
    assert dlq["items"][0]["status"] == "dead_letter"

    # Fix endpoint target URL and replay from DLQ
    patch_resp = await async_client.patch(
        f"/api/v1/endpoints/{ep['id']}",
        json={"target_url": "sim://ok"},
    )
    assert patch_resp.status_code == 200

    replay_resp = await async_client.post(
        f"/api/v1/dlq/{event_id}/replay",
        json={"reset_circuit": True},
    )
    assert replay_resp.status_code == 200
    assert replay_resp.json()["replayed_count"] == 1

    proc_resp = await async_client.post("/api/v1/deliveries/process", json={"limit": 10})
    assert proc_resp.status_code == 200
    assert proc_resp.json()["delivered"] == 1

    detail_resp = await async_client.get(f"/api/v1/events/{event_id}")
    assert detail_resp.json()["status"] == "delivered"


async def test_circuit_breaker_opens_probes_half_open_and_closes(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Circuit opens at threshold, skips while open, probes half_open, then closes."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={
            "name": "Circuit Endpoint",
            "slug": "circuit-ep",
            "target_url": "sim://fail-500",
            "max_retries": 5,
            "circuit_failure_threshold": 2,
            "circuit_recovery_seconds": 30,
        },
    )
    ep = ep_resp.json()
    ep_uuid = uuid.UUID(ep["id"])

    ev1 = await _ingest_one(
        async_client, slug="circuit-ep", secret=ep["signing_secret"], idem_key="cb-1"
    )
    ev2 = await _ingest_one(
        async_client, slug="circuit-ep", secret=ep["signing_secret"], idem_key="cb-2"
    )
    ev3 = await _ingest_one(
        async_client, slug="circuit-ep", secret=ep["signing_secret"], idem_key="cb-3"
    )

    t0 = datetime.now(UTC) + timedelta(seconds=1)
    async with db_session_factory() as session:
        summary1 = await process_due_deliveries(session, now=t0)
    # ev1 & ev2 fail -> threshold=2 reached -> circuit opens; ev3 skipped!
    assert summary1.retrying == 2
    assert summary1.skipped_circuit_open == 1

    ep_after_open = (await async_client.get(f"/api/v1/endpoints/{ep['id']}")).json()
    assert ep_after_open["circuit_state"] == "open"

    # Verify ev3 attempt was recorded as circuit_open without burning attempt_count
    ev3_detail = (await async_client.get(f"/api/v1/events/{ev3}")).json()
    assert ev3_detail["attempt_count"] == 0
    assert ev3_detail["attempts"][0]["outcome"] == "circuit_open"

    # Heal target URL, advance clock past recovery_seconds, ensure events are due
    await async_client.patch(f"/api/v1/endpoints/{ep['id']}", json={"target_url": "sim://ok"})
    t_recover = t0 + timedelta(seconds=60)

    async with db_session_factory() as session:
        for eid in (ev1, ev2, ev3):
            row = await session.get(WebhookEvent, uuid.UUID(eid))
            assert row is not None
            row.next_attempt_at = t_recover - timedelta(seconds=1)
        await session.commit()

        summary2 = await process_due_deliveries(session, now=t_recover)
    assert summary2.delivered == 3

    async with db_session_factory() as session:
        ep_row = await session.get(Endpoint, ep_uuid)
        assert ep_row is not None
        assert ep_row.circuit_state == "closed"
        assert ep_row.consecutive_failures == 0


async def test_batch_dlq_replay_by_endpoint(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Batch DLQ replay resets all dead_letter events for an endpoint and delivers them."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={
            "name": "Batch DLQ",
            "slug": "batch-dlq",
            "target_url": "sim://timeout",
            "max_retries": 1,
            "circuit_failure_threshold": 5,
        },
    )
    ep = ep_resp.json()
    await _ingest_one(async_client, slug="batch-dlq", secret=ep["signing_secret"], idem_key="b-1")
    await _ingest_one(async_client, slug="batch-dlq", secret=ep["signing_secret"], idem_key="b-2")

    async with db_session_factory() as session:
        summary = await process_due_deliveries(
            session, now=datetime.now(UTC) + timedelta(seconds=1)
        )
    assert summary.dead_lettered == 2

    await async_client.patch(f"/api/v1/endpoints/{ep['id']}", json={"target_url": "sim://ok"})
    batch_resp = await async_client.post(
        "/api/v1/dlq/replay",
        json={"endpoint_id": ep["id"], "reset_circuit": True},
    )
    assert batch_resp.status_code == 200
    assert batch_resp.json()["replayed_count"] == 2

    proc_resp = await async_client.post("/api/v1/deliveries/process", json={"limit": 10})
    assert proc_resp.json()["delivered"] == 2


async def test_outbound_delivery_signs_exact_wire_bytes(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Outbound delivery must transmit the exact canonical bytes signed by X-HookPilot-Signature."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={"name": "Wire Sig", "slug": "wire-sig", "target_url": "https://example.invalid/hook"},
    )
    ep = ep_resp.json()
    secret = str(ep["signing_secret"])

    # Ingest payload with intentionally unsorted keys
    ts = int(datetime.now(UTC).timestamp())
    inbound_body = b'{"z_field":1,"a_field":"hello","type":"order.created"}'
    inbound_sig = compute_signature(secret, ts, inbound_body)
    ingest_resp = await async_client.post(
        "/api/v1/ingest/wire-sig",
        content=inbound_body,
        headers={
            "Content-Type": "application/json",
            "X-HookPilot-Timestamp": str(ts),
            "X-HookPilot-Signature": inbound_sig,
            "X-Idempotency-Key": "wire-sig-1",
        },
    )
    assert ingest_resp.status_code == 202

    captured: list[tuple[bytes, dict[str, str]]] = []

    class CaptureTransport:
        async def send(
            self,
            *,
            url: str,
            raw_body: bytes,
            headers: dict[str, str],
            timeout_seconds: float,
        ) -> DeliveryResult:
            captured.append((raw_body, headers))
            return DeliveryResult(
                succeeded=True, outcome="succeeded", http_status=200, latency_ms=2.0
            )

    async with db_session_factory() as session:
        summary = await process_due_deliveries(
            session,
            transport=CaptureTransport(),
            now=datetime.now(UTC) + timedelta(seconds=1),
        )
    assert summary.delivered == 1
    assert len(captured) == 1

    wire_body, wire_headers = captured[0]
    verification = verify_signature(
        raw_body=wire_body,
        signature_header=wire_headers.get("X-HookPilot-Signature"),
        timestamp_header=wire_headers.get("X-HookPilot-Timestamp"),
        active_secret=str(ep["outbound_secret"]),
    )
    assert verification.valid is True


class _SlowRecordingTransport:
    """Succeeds after a short delay, so concurrent workers overlap while holding row locks."""

    def __init__(self) -> None:
        self.delivered_ids: list[str] = []

    async def send(
        self,
        *,
        url: str,
        raw_body: bytes,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> DeliveryResult:
        await asyncio.sleep(0.02)
        self.delivered_ids.append(headers["X-HookPilot-Delivery-Id"])
        return DeliveryResult(succeeded=True, outcome="succeeded", http_status=200, latency_ms=20.0)


async def test_concurrent_workers_never_deliver_an_event_twice(
    async_client: httpx.AsyncClient,
    db_engine: AsyncEngine,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Two concurrent process_due_deliveries calls split the backlog via SKIP LOCKED."""
    if db_engine.dialect.name != "postgresql":
        pytest.skip("row locking needs PostgreSQL; set TEST_DATABASE_URL")

    ep = (
        await async_client.post(
            "/api/v1/endpoints",
            json={"name": "Concurrent", "slug": "concurrent-ep", "target_url": "sim://ok"},
        )
    ).json()
    event_ids = {
        await _ingest_one(
            async_client, slug="concurrent-ep", secret=ep["signing_secret"], idem_key=f"cc-{i}"
        )
        for i in range(20)
    }

    transport = _SlowRecordingTransport()
    now = datetime.now(UTC) + timedelta(seconds=1)

    async def worker() -> int:
        async with db_session_factory() as session:
            summary = await process_due_deliveries(
                session, transport=transport, limit=10, now=now
            )
        return summary.processed

    processed = await asyncio.gather(worker(), worker())

    duplicates = [eid for eid, n in Counter(transport.delivered_ids).items() if n > 1]
    assert duplicates == []
    assert set(transport.delivered_ids) == event_ids
    assert processed == [10, 10]

    async with db_session_factory() as session:
        rows = (
            await session.execute(
                select(WebhookEvent.status, WebhookEvent.attempt_count).where(
                    WebhookEvent.endpoint_id == uuid.UUID(ep["id"])
                )
            )
        ).all()
    assert len(rows) == 20
    assert all(status == "delivered" and attempts == 1 for status, attempts in rows)
