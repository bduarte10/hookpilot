"""Tests for HMAC verification, anti-replay, sequential dedup, and concurrency races."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hookpilot.models.webhook import WebhookEvent
from hookpilot.services.hmac_auth import compute_signature


async def _create_endpoint(client: httpx.AsyncClient, slug: str = "ingest-test") -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/endpoints",
        json={"name": "Ingest Test", "slug": slug, "target_url": "sim://ok"},
    )
    assert resp.status_code == 201
    data = resp.json()
    return str(data["id"]), str(data["signing_secret"])


def _signed_headers(
    secret: str,
    raw_body: bytes,
    *,
    idempotency_key: str,
    timestamp: int | None = None,
) -> dict[str, str]:
    ts = timestamp if timestamp is not None else int(datetime.now(UTC).timestamp())
    sig = compute_signature(secret, ts, raw_body)
    return {
        "Content-Type": "application/json",
        "X-HookPilot-Timestamp": str(ts),
        "X-HookPilot-Signature": sig,
        "X-Idempotency-Key": idempotency_key,
    }


async def test_valid_hmac_ingest_and_sequential_dedup(
    async_client: httpx.AsyncClient,
) -> None:
    """Valid signed request returns 202; sequential duplicate returns 200 with same event_id."""
    _, secret = await _create_endpoint(async_client)
    body = json.dumps({"type": "order.created", "amount": 1200}).encode("utf-8")
    headers = _signed_headers(secret, body, idempotency_key="idem-seq-001")

    first = await async_client.post("/api/v1/ingest/ingest-test", content=body, headers=headers)
    assert first.status_code == 202
    first_data = first.json()
    assert first_data["deduplicated"] is False
    assert first_data["status"] == "pending"

    second = await async_client.post("/api/v1/ingest/ingest-test", content=body, headers=headers)
    assert second.status_code == 200
    second_data = second.json()
    assert second_data["deduplicated"] is True
    assert second_data["event_id"] == first_data["event_id"]


async def test_hmac_rejects_bad_signature_tampered_body_stale_ts_and_missing_key(
    async_client: httpx.AsyncClient,
) -> None:
    """Ingest rejects invalid signatures, tampered bodies, stale timestamps, and missing keys."""
    _, secret = await _create_endpoint(async_client, slug="security-checks")
    body = json.dumps({"type": "payment.succeeded", "amount": 500}).encode("utf-8")

    # Invalid signature
    bad_sig_headers = _signed_headers(secret, body, idempotency_key="k1")
    bad_sig_headers["X-HookPilot-Signature"] = "v1=" + ("a" * 64)
    resp_bad_sig = await async_client.post(
        "/api/v1/ingest/security-checks", content=body, headers=bad_sig_headers
    )
    assert resp_bad_sig.status_code == 401

    # Tampered body
    valid_headers = _signed_headers(secret, body, idempotency_key="k2")
    tampered_body = json.dumps({"type": "payment.succeeded", "amount": 999999}).encode("utf-8")
    resp_tampered = await async_client.post(
        "/api/v1/ingest/security-checks", content=tampered_body, headers=valid_headers
    )
    assert resp_tampered.status_code == 401

    # Stale timestamp (> 300s old)
    stale_ts = int((datetime.now(UTC) - timedelta(seconds=600)).timestamp())
    stale_headers = _signed_headers(secret, body, idempotency_key="k3", timestamp=stale_ts)
    resp_stale = await async_client.post(
        "/api/v1/ingest/security-checks", content=body, headers=stale_headers
    )
    assert resp_stale.status_code == 401

    # Missing idempotency key
    no_key_headers = _signed_headers(secret, body, idempotency_key="k4")
    del no_key_headers["X-Idempotency-Key"]
    resp_no_key = await async_client.post(
        "/api/v1/ingest/security-checks", content=body, headers=no_key_headers
    )
    assert resp_no_key.status_code == 400

    # Oversized idempotency key (> 255 chars) returns clean 400
    long_key_headers = _signed_headers(secret, body, idempotency_key="x" * 256)
    resp_long_key = await async_client.post(
        "/api/v1/ingest/security-checks", content=body, headers=long_key_headers
    )
    assert resp_long_key.status_code == 400

    # Sensitive headers are redacted before persistence
    secret_headers = _signed_headers(secret, body, idempotency_key="k-redact")
    secret_headers["Authorization"] = "Bearer super-secret-token"
    secret_headers["X-Api-Key"] = "sk_live_12345"
    resp_redact = await async_client.post(
        "/api/v1/ingest/security-checks", content=body, headers=secret_headers
    )
    assert resp_redact.status_code == 202
    detail = (await async_client.get(f"/api/v1/events/{resp_redact.json()['event_id']}")).json()
    assert detail["headers"]["authorization"] == "[REDACTED]"
    assert detail["headers"]["x-api-key"] == "[REDACTED]"


async def test_concurrent_duplicate_ingest_race_enforces_single_row(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """10 concurrent identical signed requests produce 1x 202, 9x 200, and 1 DB row."""
    _, secret = await _create_endpoint(async_client, slug="race-test")
    body = json.dumps({"type": "invoice.paid", "id": "inv_race_1"}).encode("utf-8")
    headers = _signed_headers(secret, body, idempotency_key="race-key-001")

    responses = await asyncio.gather(
        *[
            async_client.post("/api/v1/ingest/race-test", content=body, headers=headers)
            for _ in range(10)
        ]
    )

    statuses = [resp.status_code for resp in responses]
    assert statuses.count(202) == 1
    assert statuses.count(200) == 9

    payloads = [resp.json() for resp in responses]
    event_ids = {item["event_id"] for item in payloads}
    assert len(event_ids) == 1
    assert sum(1 for item in payloads if item["deduplicated"] is False) == 1
    assert sum(1 for item in payloads if item["deduplicated"] is True) == 9

    async with db_session_factory() as session:
        count = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(WebhookEvent)
                    .where(WebhookEvent.idempotency_key == "race-key-001")
                )
            ).scalar_one()
        )
    assert count == 1
