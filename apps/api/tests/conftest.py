"""Shared pytest fixtures backed by an isolated async database per test.

By default every test gets its own SQLite file with the schema built from
metadata. When ``TEST_DATABASE_URL`` points at PostgreSQL, the schema must
already exist (``alembic upgrade head``) and every table is truncated before
each test.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

import hookpilot.models  # noqa: F401
from hookpilot.db.session import Base, get_async_session
from hookpilot.main import create_app

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture
async def db_engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    """Yield an async engine on an empty database for this test."""
    if TEST_DATABASE_URL:
        engine = await _postgres_engine(TEST_DATABASE_URL)
    else:
        engine = await _sqlite_engine(tmp_path / "hookpilot_test.db")
    try:
        yield engine
    finally:
        await engine.dispose()


async def _sqlite_engine(db_file: Path) -> AsyncEngine:
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file}",
        connect_args={"timeout": 15},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def _postgres_engine(url: str) -> AsyncEngine:
    engine = create_async_engine(url)
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture
def db_session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Return an async_sessionmaker bound to the per-test engine."""
    return async_sessionmaker(db_engine, expire_on_commit=False)


@pytest.fixture
async def api_app(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[FastAPI]:
    """Create FastAPI app with get_async_session overridden to the test DB."""
    app = create_app(enable_worker=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_async_session] = _override_session
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
async def async_client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """Return an HTTPX AsyncClient wired to the FastAPI ASGI app."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api_app),
        base_url="http://test",
    ) as client:
        yield client
