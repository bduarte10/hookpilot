"""Async SQLAlchemy engine, session factory, and connectivity check."""

import asyncio
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from hookpilot.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


@lru_cache(maxsize=4)
def get_engine(database_url: str) -> AsyncEngine:
    """Create or retrieve a cached async SQLAlchemy engine."""
    return create_async_engine(database_url, pool_pre_ping=True)


def get_session_factory(database_url: str) -> async_sessionmaker[AsyncSession]:
    """Return an async session maker bound to the engine."""
    return async_sessionmaker(get_engine(database_url), expire_on_commit=False)


async def get_async_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session."""
    settings = get_settings()
    session_factory = get_session_factory(settings.database_url)
    async with session_factory() as session:
        yield session


async def check_db_connection(database_url: str) -> Literal["connected", "unavailable"]:
    """Probe PostgreSQL connectivity with a bounded timeout."""
    probe_engine = create_async_engine(
        database_url,
        pool_pre_ping=False,
        connect_args={"timeout": 1.5},
    )
    try:
        async with asyncio.timeout(1.5):
            async with probe_engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return "connected"
    except Exception:
        return "unavailable"
    finally:
        await probe_engine.dispose()
