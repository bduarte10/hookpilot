"""UTC datetime normalization helpers for cross-dialect (Postgres/SQLite) consistency."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def as_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware in UTC (SQLite strips tzinfo on read)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)
