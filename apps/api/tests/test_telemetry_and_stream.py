"""Tests for SLA telemetry aggregation and EventBus SSE pub/sub lifecycle."""

from __future__ import annotations

import httpx

from hookpilot.services.event_bus import EventBus


async def test_telemetry_overview_aggregates_events_latency_and_drift(
    async_client: httpx.AsyncClient,
) -> None:
    """GET /api/v1/telemetry/overview reports success rate, latency percentiles, and open drift."""
    sim_resp = await async_client.post(
        "/api/v1/simulator/run",
        json={
            "scenarios": ["valid", "duplicate", "schema_mutated"],
            "process_immediately": True,
        },
    )
    assert sim_resp.status_code == 200

    overview_resp = await async_client.get("/api/v1/telemetry/overview")
    assert overview_resp.status_code == 200
    data = overview_resp.json()

    assert data["total_events"] == 3
    assert data["delivered_count"] == 3
    assert data["dead_letter_count"] == 0
    assert data["success_rate_pct"] == 100.0
    assert data["open_drift_alerts"] == 1
    assert data["latency_p50_ms"] is not None
    assert data["latency_p95_ms"] is not None
    assert len(data["endpoints"]) == 1
    assert data["endpoints"][0]["slug"] == "chaos-demo"
    assert data["endpoints"][0]["open_drift_alerts"] == 1


async def test_event_bus_subscribe_publish_and_cleanup() -> None:
    """EventBus delivers bounded messages and cleans up queues on unsubscribe."""
    bus = EventBus(max_queue_size=2)
    assert bus.subscriber_count == 0

    async with bus.subscribe() as queue:
        assert bus.subscriber_count == 1
        bus.publish("event_ingested", {"id": "1"})
        bus.publish("event_ingested", {"id": "2"})
        bus.publish("event_ingested", {"id": "3"})  # drops oldest ("1") without blocking

        first = queue.get_nowait()
        second = queue.get_nowait()
        assert first["data"]["id"] == "2"
        assert second["data"]["id"] == "3"

    assert bus.subscriber_count == 0
