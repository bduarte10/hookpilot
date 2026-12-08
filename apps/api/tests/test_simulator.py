"""Tests for the built-in chaotic client webhook simulator."""

from __future__ import annotations

import httpx


async def test_chaos_simulator_runs_all_scenarios(async_client: httpx.AsyncClient) -> None:
    """POST /api/v1/simulator/run exercises valid, duplicate, bad_signature, stale_ts, and drift."""
    resp = await async_client.post(
        "/api/v1/simulator/run",
        json={
            "scenarios": [
                "valid",
                "duplicate",
                "bad_signature",
                "stale_timestamp",
                "schema_mutated",
            ],
            "process_immediately": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["endpoint_slug"] == "chaos-demo"

    by_scenario = {item["scenario"]: item for item in data["outcomes"]}
    assert by_scenario["valid"]["accepted"] is True
    assert by_scenario["valid"]["http_status"] == 202

    assert by_scenario["duplicate"]["accepted"] is True
    assert by_scenario["duplicate"]["deduplicated"] is True
    assert by_scenario["duplicate"]["http_status"] == 200

    assert by_scenario["bad_signature"]["accepted"] is False
    assert by_scenario["bad_signature"]["http_status"] == 401

    assert by_scenario["stale_timestamp"]["accepted"] is False
    assert by_scenario["stale_timestamp"]["http_status"] == 401

    assert by_scenario["schema_mutated"]["accepted"] is True
    assert by_scenario["schema_mutated"]["http_status"] == 202

    # 3 distinct accepted events (valid, duplicate-first, schema_mutated) delivered to sim://ok
    assert data["delivery_summary"] is not None
    assert data["delivery_summary"]["delivered"] == 3

    demo = (await async_client.get(f"/api/v1/endpoints/{data['endpoint_id']}")).json()
    assert demo["outbound_secret_preview"].startswith("whout_")
    assert demo["outbound_shares_inbound_secret"] is False
