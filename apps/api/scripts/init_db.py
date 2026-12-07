"""Initialize database tables directly via SQLAlchemy metadata (for local QA/dev)."""

from __future__ import annotations

import asyncio

import hookpilot.models  # noqa: F401
from hookpilot.config import get_settings
from hookpilot.db.session import Base, get_engine


async def init_database() -> None:
    """Create all ORM tables against the configured DATABASE_URL."""
    settings = get_settings()
    engine = get_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print(f"Initialized database schema at {settings.database_url}.")


if __name__ == "__main__":
    asyncio.run(init_database())
