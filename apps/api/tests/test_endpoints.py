"""Tests for endpoint CRUD, masked secret previews, and secret rotation grace periods."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hookpilot.models.webhook import Endpoint
from hookpilot.services.hmac_auth import compute_signature, verify_signature


async def test_create_endpoint_masks_secret_on_subsequent_reads(
    async_client: httpx.AsyncClient,
) -> None:
    """Raw signing_secret is returned once on POST and masked on GET endpoints."""
    create_resp = await async_client.post(
        "/api/v1/endpoints",
        json={
            "name": "Acme Billing",
            "slug": "acme-billing",
            "target_url": "sim://ok",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["signing_secret"].startswith("whsec_")
    assert "..." in created["secret_preview"]
    assert created["signing_secret"] != created["secret_preview"]

    list_resp = await async_client.get("/api/v1/endpoints")
    assert list_resp.status_code == 200
    listed = list_resp.json()
    assert listed["total"] == 1
    assert "signing_secret" not in listed["items"][0]
    assert listed["items"][0]["secret_preview"] == created["secret_preview"]

    get_resp = await async_client.get(f"/api/v1/endpoints/{created['id']}")
    assert get_resp.status_code == 200
    assert "signing_secret" not in get_resp.json()


async def test_duplicate_endpoint_slug_returns_409(
    async_client: httpx.AsyncClient,
) -> None:
    """Registering two endpoints with the same slug returns 409 Conflict."""
    payload = {
        "name": "Stripe Prod",
        "slug": "stripe-prod",
        "target_url": "sim://ok",
    }
    first = await async_client.post("/api/v1/endpoints", json=payload)
    assert first.status_code == 201

    second = await async_client.post("/api/v1/endpoints", json=payload)
    assert second.status_code == 409


async def test_update_and_rotate_secret_with_grace_period(
    async_client: httpx.AsyncClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Secret rotation accepts both active and previous secret during grace period only."""
    create_resp = await async_client.post(
        "/api/v1/endpoints",
        json={
            "name": "ERP Sync",
            "slug": "erp-sync",
            "target_url": "sim://ok",
        },
    )
    created = create_resp.json()
    endpoint_id = created["id"]
    old_secret = created["signing_secret"]

    patch_resp = await async_client.patch(
        f"/api/v1/endpoints/{endpoint_id}",
        json={"max_retries": 7, "target_url": "sim://slow?delay_ms=10"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["max_retries"] == 7
    assert patch_resp.json()["target_url"] == "sim://slow?delay_ms=10"

    rotate_resp = await async_client.post(
        f"/api/v1/endpoints/{endpoint_id}/rotate-secret",
        json={"grace_period_seconds": 3600},
    )
    assert rotate_resp.status_code == 200
    rotated = rotate_resp.json()
    new_secret = rotated["signing_secret"]
    assert new_secret != old_secret
    assert rotated["previous_secret_expires_at"] is not None

    now = datetime.now(UTC)
    ts = int(now.timestamp())
    raw_body = b'{"event":"test"}'
    old_sig = compute_signature(old_secret, ts, raw_body)
    new_sig = compute_signature(new_secret, ts, raw_body)

    async with db_session_factory() as session:
        ep = await session.get(Endpoint, uuid.UUID(endpoint_id))
        assert ep is not None

        res_old_in_grace = verify_signature(
            raw_body=raw_body,
            signature_header=old_sig,
            timestamp_header=str(ts),
            active_secret=ep.signing_secret,
            previous_secret=ep.previous_secret,
            previous_secret_expires_at=ep.previous_secret_expires_at,
            now=now,
        )
        assert res_old_in_grace.valid is True
        assert res_old_in_grace.matched_previous_secret is True

        res_new = verify_signature(
            raw_body=raw_body,
            signature_header=new_sig,
            timestamp_header=str(ts),
            active_secret=ep.signing_secret,
            previous_secret=ep.previous_secret,
            previous_secret_expires_at=ep.previous_secret_expires_at,
            now=now,
        )
        assert res_new.valid is True

        expired_now = now + timedelta(seconds=7200)
        expired_ts = int(expired_now.timestamp())
        expired_old_sig = compute_signature(old_secret, expired_ts, raw_body)
        res_old_expired = verify_signature(
            raw_body=raw_body,
            signature_header=expired_old_sig,
            timestamp_header=str(expired_ts),
            active_secret=ep.signing_secret,
            previous_secret=ep.previous_secret,
            previous_secret_expires_at=ep.previous_secret_expires_at,
            now=expired_now,
        )
        assert res_old_expired.valid is False
