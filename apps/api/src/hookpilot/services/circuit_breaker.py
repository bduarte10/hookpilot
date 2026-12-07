"""Deterministic per-endpoint circuit breaker transitions."""

from __future__ import annotations

from datetime import datetime

from hookpilot.services.time_utils import as_utc


def evaluate_circuit_before_delivery(
    state: str,
    opened_at: datetime | None,
    recovery_seconds: int,
    now: datetime,
) -> tuple[bool, str]:
    """Return (allow_request, next_state) before attempting an outbound delivery."""
    current = as_utc(now)
    if state == "closed":
        return True, "closed"
    if state == "half_open":
        return True, "half_open"
    if state == "open":
        if opened_at is None:
            return False, "open"
        elapsed = (current - as_utc(opened_at)).total_seconds()
        if elapsed >= recovery_seconds:
            return True, "half_open"
        return False, "open"
    return True, "closed"


def record_delivery_success() -> tuple[str, int, None]:
    """Reset circuit breaker state after a successful delivery."""
    return "closed", 0, None


def record_delivery_failure(
    state: str,
    consecutive_failures: int,
    threshold: int,
    now: datetime,
) -> tuple[str, int, datetime | None]:
    """Update circuit breaker state after a failed delivery or timeout."""
    next_failures = consecutive_failures + 1
    current = as_utc(now)
    if state == "half_open" or next_failures >= threshold:
        return "open", next_failures, current
    return "closed", next_failures, None
