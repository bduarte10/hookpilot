"""Tests for JSON Schema inference, schema drift alerts, and Human-in-the-Loop resolution."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx

from hookpilot.services.hmac_auth import compute_signature
from hookpilot.services.schema_drift import infer_json_schema


def test_infer_json_schema_distinguishes_bool_from_int() -> None:
    """Boolean values must infer type=boolean rather than integer."""
    schema = infer_json_schema({"paid": True, "amount": 42, "rate": 1.5, "tags": ["a"]})
    props = schema["properties"]
    assert props["paid"]["type"] == "boolean"
    assert props["amount"]["type"] == "integer"
    assert props["rate"]["type"] == "number"
    assert props["tags"]["type"] == "array"
    assert props["tags"]["items"]["type"] == "string"


async def _send_signed(
    client: httpx.AsyncClient,
    *,
    slug: str,
    secret: str,
    idem_key: str,
    payload: dict[str, object],
) -> httpx.Response:
    ts = int(datetime.now(UTC).timestamp())
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = compute_signature(secret, ts, body)
    return await client.post(
        f"/api/v1/ingest/{slug}",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-HookPilot-Timestamp": str(ts),
            "X-HookPilot-Signature": sig,
            "X-Idempotency-Key": idem_key,
        },
    )


async def test_schema_drift_detects_type_change_removal_addition_and_baseline_accept(
    async_client: httpx.AsyncClient,
) -> None:
    """Baseline is set on first event; mutations trigger alerts; accept-baseline updates schema."""
    ep_resp = await async_client.post(
        "/api/v1/endpoints",
        json={"name": "Drift Test", "slug": "drift-ep", "target_url": "sim://ok"},
    )
    ep = ep_resp.json()
    secret = str(ep["signing_secret"])

    # 1. Baseline event -> 0 alerts
    r1 = await _send_signed(
        async_client,
        slug="drift-ep",
        secret=secret,
        idem_key="d-1",
        payload={"type": "invoice.paid", "amount_cents": 4900, "currency": "USD"},
    )
    assert r1.status_code == 202
    assert (await async_client.get("/api/v1/drift/alerts")).json()["total"] == 0

    # 2. Breaking mutation (amount_cents int -> str) + added field
    r2 = await _send_signed(
        async_client,
        slug="drift-ep",
        secret=secret,
        idem_key="d-2",
        payload={
            "type": "invoice.paid",
            "amount_cents": "49.00",
            "currency": "USD",
            "extra_flag": True,
        },
    )
    assert r2.status_code == 202

    alerts_resp = await async_client.get("/api/v1/drift/alerts", params={"status": "open"})
    alerts = alerts_resp.json()
    assert alerts["total"] == 1
    alert = alerts["items"][0]
    assert alert["severity"] == "breaking"
    diff_map = {(d["path"], d["change_type"]): d for d in alert["diffs"]}
    assert ("amount_cents", "type_changed") in diff_map
    assert diff_map[("amount_cents", "type_changed")]["expected_type"] == "integer"
    assert diff_map[("amount_cents", "type_changed")]["actual_type"] == "string"
    assert ("extra_flag", "added") in diff_map

    # 3. Missing required field -> breaking removal alert
    r3 = await _send_signed(
        async_client,
        slug="drift-ep",
        secret=secret,
        idem_key="d-3",
        payload={"type": "invoice.paid", "amount_cents": 1200},
    )
    assert r3.status_code == 202
    all_open = (await async_client.get("/api/v1/drift/alerts", params={"status": "open"})).json()
    assert all_open["total"] == 2
    removal_alert = all_open["items"][0]
    assert any(
        d["path"] == "currency" and d["change_type"] == "removed"
        for d in removal_alert["diffs"]
    )

    # 4. Acknowledge the removal alert
    ack_resp = await async_client.post(f"/api/v1/drift/alerts/{removal_alert['id']}/acknowledge")
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    # 5. Accept the mutated schema (alert from r2) as the new baseline
    accept_resp = await async_client.post(f"/api/v1/drift/alerts/{alert['id']}/accept-baseline")
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == "baseline_updated"

    # 6. Sending another payload matching the new baseline produces zero new open alerts
    r4 = await _send_signed(
        async_client,
        slug="drift-ep",
        secret=secret,
        idem_key="d-4",
        payload={
            "type": "invoice.paid",
            "amount_cents": "99.00",
            "currency": "EUR",
            "extra_flag": False,
        },
    )
    assert r4.status_code == 202
    remaining_open = (
        await async_client.get("/api/v1/drift/alerts", params={"status": "open"})
    ).json()
    assert remaining_open["total"] == 0
