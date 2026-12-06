"""Tests for /api/v1/health and OpenAPI schema generation."""

from typing import Literal

import httpx
import pytest

from hookpilot.db import session as db_session
from hookpilot.main import create_app


async def test_health_ok_when_database_connected(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/v1/health returns status=ok when Postgres check succeeds."""

    async def fake_check(_url: str) -> Literal["connected", "unavailable"]:
        return "connected"

    monkeypatch.setattr(db_session, "check_db_connection", fake_check)
    app = create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["service"] == "HookPilot API"
    assert payload["version"] == "0.1.0"
    assert "timestamp" in payload


async def test_health_degraded_when_database_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/v1/health returns status=degraded when Postgres check fails."""

    async def fake_check(_url: str) -> Literal["connected", "unavailable"]:
        return "unavailable"

    monkeypatch.setattr(db_session, "check_db_connection", fake_check)
    app = create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "unavailable"


def test_openapi_contains_health_operation() -> None:
    """Generated OpenAPI schema exposes /api/v1/health with operationId getHealth."""
    app = create_app()
    schema = app.openapi()

    paths = schema.get("paths", {})
    assert "/api/v1/health" in paths
    assert paths["/api/v1/health"]["get"]["operationId"] == "getHealth"
