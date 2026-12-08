"""Constant-time HMAC-SHA256 webhook signature generation and verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime

from hookpilot.services.time_utils import as_utc, utc_now


@dataclass(frozen=True)
class SignatureVerificationResult:
    """Result of validating an inbound webhook signature and timestamp."""

    valid: bool
    reason: str | None = None
    matched_previous_secret: bool = False


INBOUND_SECRET_PREFIX = "whsec_"
OUTBOUND_SECRET_PREFIX = "whout_"


def generate_signing_secret(prefix: str = INBOUND_SECRET_PREFIX) -> str:
    """Generate a high-entropy webhook signing secret."""
    return f"{prefix}{secrets.token_hex(24)}"


def live_secrets(
    active: str,
    previous: str | None,
    previous_expires_at: datetime | None,
    now: datetime,
) -> list[str]:
    """Return the active secret, followed by the previous one while its grace period lasts."""
    if (
        previous is not None
        and previous_expires_at is not None
        and as_utc(now) < as_utc(previous_expires_at)
    ):
        return [active, previous]
    return [active]


def mask_secret(secret: str) -> str:
    """Return a masked preview of a signing secret safe for API reads."""
    if len(secret) <= 14:
        return f"{secret[:4]}...{secret[-2:]}"
    return f"{secret[:10]}...{secret[-4:]}"


def compute_signature(secret: str, timestamp: int, raw_body: bytes) -> str:
    """Compute v1 HMAC-SHA256 signature over '<timestamp>.<raw_body>'."""
    signed_payload = f"{timestamp}.".encode() + raw_body
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"v1={digest}"


def verify_signature(
    *,
    raw_body: bytes,
    signature_header: str | None,
    timestamp_header: str | None,
    active_secret: str,
    previous_secret: str | None = None,
    previous_secret_expires_at: datetime | None = None,
    tolerance_seconds: int = 300,
    now: datetime | None = None,
) -> SignatureVerificationResult:
    """Verify HMAC signature and anti-replay timestamp tolerance in constant time."""
    if not timestamp_header:
        return SignatureVerificationResult(
            valid=False, reason="Missing X-HookPilot-Timestamp header"
        )
    if not signature_header:
        return SignatureVerificationResult(
            valid=False, reason="Missing X-HookPilot-Signature header"
        )

    try:
        timestamp = int(timestamp_header.strip())
    except ValueError:
        return SignatureVerificationResult(
            valid=False, reason="Invalid X-HookPilot-Timestamp header"
        )

    current_time = as_utc(now) if now is not None else utc_now()
    current_ts = int(current_time.timestamp())
    if abs(current_ts - timestamp) > tolerance_seconds:
        return SignatureVerificationResult(
            valid=False, reason="Webhook timestamp outside anti-replay tolerance window"
        )

    header_value = signature_header.strip()
    if not header_value.startswith("v1="):
        return SignatureVerificationResult(valid=False, reason="Unsupported signature version")

    expected_active = compute_signature(active_secret, timestamp, raw_body)
    if hmac.compare_digest(header_value, expected_active):
        return SignatureVerificationResult(valid=True)

    if (
        previous_secret is not None
        and previous_secret_expires_at is not None
        and current_time < as_utc(previous_secret_expires_at)
    ):
        expected_prev = compute_signature(previous_secret, timestamp, raw_body)
        if hmac.compare_digest(header_value, expected_prev):
            return SignatureVerificationResult(valid=True, matched_previous_secret=True)

    return SignatureVerificationResult(valid=False, reason="Invalid webhook signature")
