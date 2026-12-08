"""Migration oracle for spec 0004, run against a throwaway database at revision 0002."""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from hookpilot.db.session import get_async_session

API_DIR = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0002_phase2_schema_drift"


@pytest.fixture
async def empty_database_url(tmp_path: Path) -> AsyncIterator[str]:
    """Yield the URL of an empty database that Alembic can migrate from scratch."""
    server_url = os.environ.get("TEST_DATABASE_URL", "")
    if not server_url:
        yield f"sqlite+aiosqlite:///{tmp_path / 'migration.db'}"
        return

    name = f"migration_{uuid.uuid4().hex}"
    admin = create_async_engine(server_url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(server_url).set(database=name).render_as_string(hide_password=False)
    finally:
        async with admin.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        await admin.dispose()


def _alembic(database_url: str, *args: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=API_DIR,
        env={**os.environ, "DATABASE_URL": database_url},
        check=True,
    )


async def test_migration_copies_the_secret_and_flags_the_endpoint_until_rotation(
    empty_database_url: str,
    api_app: FastAPI,
    async_client: httpx.AsyncClient,
) -> None:
    _alembic(empty_database_url, "upgrade", PREVIOUS_REVISION)
    endpoints = sa.table(
        "endpoints",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("slug", sa.String()),
        sa.column("target_url", sa.String()),
        sa.column("signing_secret", sa.String()),
        sa.column("is_active", sa.Boolean()),
        sa.column("max_retries", sa.Integer()),
        sa.column("circuit_state", sa.String()),
        sa.column("consecutive_failures", sa.Integer()),
        sa.column("circuit_failure_threshold", sa.Integer()),
        sa.column("circuit_recovery_seconds", sa.Integer()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("outbound_secret", sa.String()),
    )
    endpoint_id = uuid.uuid4()
    now = datetime.now(UTC)
    engine = create_async_engine(empty_database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                endpoints.insert().values(
                    id=endpoint_id,
                    name="Legacy",
                    slug="legacy-ep",
                    target_url="sim://ok",
                    signing_secret="whsec_legacy",
                    is_active=True,
                    max_retries=5,
                    circuit_state="closed",
                    consecutive_failures=0,
                    circuit_failure_threshold=5,
                    circuit_recovery_seconds=60,
                    created_at=now,
                    updated_at=now,
                )
            )

        _alembic(empty_database_url, "upgrade", "head")
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    sa.select(endpoints.c.signing_secret, endpoints.c.outbound_secret)
                )
            ).one()
        assert row.outbound_secret == row.signing_secret == "whsec_legacy"

        factory = async_sessionmaker(engine, expire_on_commit=False)

        async def _session() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        api_app.dependency_overrides[get_async_session] = _session
        url = f"/api/v1/endpoints/{endpoint_id}"
        assert (await async_client.get(url)).json()["outbound_shares_inbound_secret"] is True

        # The old inbound secret stays live during grace, so the flag stays set.
        await async_client.post(f"{url}/rotate-secret", json={"grace_period_seconds": 3600})
        assert (await async_client.get(url)).json()["outbound_shares_inbound_secret"] is True

        await async_client.post(f"{url}/rotate-secret", json={"grace_period_seconds": 0})
        assert (await async_client.get(url)).json()["outbound_shares_inbound_secret"] is False
    finally:
        await engine.dispose()

    _alembic(empty_database_url, "downgrade", PREVIOUS_REVISION)
