"""Bounded exponential backoff with jitter for webhook retries."""

from __future__ import annotations

import random


def compute_retry_delay_seconds(
    attempt_number: int,
    *,
    base_seconds: float = 1.0,
    max_seconds: float = 300.0,
    jitter_ratio: float = 0.25,
    rng: random.Random | None = None,
) -> float:
    """Compute bounded exponential backoff delay in seconds with symmetric jitter."""
    exponent = max(attempt_number - 1, 0)
    raw = min(max_seconds, base_seconds * float(2**exponent))
    generator = rng if rng is not None else random
    factor = generator.uniform(1.0 - jitter_ratio, 1.0 + jitter_ratio)
    return max(0.1, min(max_seconds, raw * factor))
