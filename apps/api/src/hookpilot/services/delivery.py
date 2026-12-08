"""Webhook delivery transport, retry scheduler, circuit breaker integration, and DLQ replay."""

from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hookpilot.models.webhook import DeliveryAttempt, Endpoint, WebhookEvent
from hookpilot.services.backoff import compute_retry_delay_seconds
from hookpilot.services.circuit_breaker import (
    evaluate_circuit_before_delivery,
    record_delivery_failure,
    record_delivery_success,
)
from hookpilot.services.event_bus import event_bus
from hookpilot.services.hmac_auth import compute_signature, live_secrets
from hookpilot.services.time_utils import as_utc, utc_now


@dataclass(frozen=True)
class DeliveryResult:
    """Outcome of a single outbound webhook HTTP or simulated delivery."""

    succeeded: bool
    outcome: Literal["succeeded", "failed", "timeout"]
    http_status: int | None
    latency_ms: float
    response_excerpt: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class DeliveryBatchSummary:
    """Counts produced by one pass of process_due_deliveries."""

    processed: int
    delivered: int
    retrying: int
    dead_lettered: int
    skipped_circuit_open: int


class DeliveryTransport(Protocol):
    """Protocol for outbound webhook delivery transports."""

    async def send(
        self,
        *,
        url: str,
        raw_body: bytes,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> DeliveryResult:
        """Send an outbound webhook raw JSON payload to target URL."""
        ...


class HttpDeliveryTransport:
    """Delivers webhooks via built-in sim:// targets or real HTTP endpoints."""

    async def send(
        self,
        *,
        url: str,
        raw_body: bytes,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> DeliveryResult:
        """Dispatch a webhook to sim:// chaos targets or live http(s) endpoints."""
        if url.startswith("sim://"):
            return await self._send_simulated(url)
        return await self._send_http(
            url=url,
            raw_body=raw_body,
            headers=headers,
            timeout_seconds=timeout_seconds,
        )

    async def _send_simulated(self, url: str) -> DeliveryResult:
        parsed = urlparse(url)
        mode = parsed.netloc.lower()
        query = parse_qs(parsed.query)

        if mode == "ok":
            return DeliveryResult(
                succeeded=True,
                outcome="succeeded",
                http_status=200,
                latency_ms=4.5,
                response_excerpt='{"ok":true,"simulated":true}',
            )

        if mode == "timeout":
            return DeliveryResult(
                succeeded=False,
                outcome="timeout",
                http_status=None,
                latency_ms=1000.0,
                error_message="Simulated downstream request timeout",
            )

        if mode.startswith("fail"):
            status_code = 500
            if mode.startswith("fail-") and mode[5:].isdigit():
                status_code = int(mode[5:])
            elif "status" in query and query["status"][0].isdigit():
                status_code = int(query["status"][0])
            return DeliveryResult(
                succeeded=False,
                outcome="failed",
                http_status=status_code,
                latency_ms=8.0,
                response_excerpt=f'{{"error":"simulated HTTP {status_code}"}}',
                error_message=f"Target responded with HTTP {status_code}",
            )

        if mode == "flaky":
            fail_rate = float(query.get("fail_rate", ["0.5"])[0])
            if random.random() < fail_rate:
                return DeliveryResult(
                    succeeded=False,
                    outcome="failed",
                    http_status=503,
                    latency_ms=12.0,
                    response_excerpt='{"error":"simulated flaky failure"}',
                    error_message="Simulated flaky endpoint returned HTTP 503",
                )
            return DeliveryResult(
                succeeded=True,
                outcome="succeeded",
                http_status=200,
                latency_ms=6.0,
                response_excerpt='{"ok":true,"flaky":"passed"}',
            )

        if mode == "slow":
            delay_ms = min(500.0, max(1.0, float(query.get("delay_ms", ["50"])[0])))
            await asyncio.sleep(delay_ms / 1000.0)
            return DeliveryResult(
                succeeded=True,
                outcome="succeeded",
                http_status=200,
                latency_ms=delay_ms,
                response_excerpt='{"ok":true,"slow":true}',
            )

        return DeliveryResult(
            succeeded=False,
            outcome="failed",
            http_status=400,
            latency_ms=1.0,
            error_message=f"Unknown simulator target: {url}",
        )

    async def _send_http(
        self,
        *,
        url: str,
        raw_body: bytes,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> DeliveryResult:
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                response = await client.post(url, content=raw_body, headers=headers)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            excerpt = response.text[:500] if response.text else None
            if 200 <= response.status_code < 300:
                return DeliveryResult(
                    succeeded=True,
                    outcome="succeeded",
                    http_status=response.status_code,
                    latency_ms=elapsed_ms,
                    response_excerpt=excerpt,
                )
            return DeliveryResult(
                succeeded=False,
                outcome="failed",
                http_status=response.status_code,
                latency_ms=elapsed_ms,
                response_excerpt=excerpt,
                error_message=f"Target responded with HTTP {response.status_code}",
            )
        except httpx.TimeoutException:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return DeliveryResult(
                succeeded=False,
                outcome="timeout",
                http_status=None,
                latency_ms=elapsed_ms,
                error_message=f"Request timed out after {timeout_seconds}s",
            )
        except httpx.HTTPError as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return DeliveryResult(
                succeeded=False,
                outcome="failed",
                http_status=None,
                latency_ms=elapsed_ms,
                error_message=str(exc)[:500],
            )


def _build_outbound_request(
    event: WebhookEvent,
    endpoint: Endpoint,
    now: datetime,
) -> tuple[bytes, dict[str, str]]:
    timestamp = int(now.timestamp())
    body_bytes = json.dumps(event.payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = " ".join(
        compute_signature(secret, timestamp, body_bytes)
        for secret in live_secrets(
            endpoint.outbound_secret,
            endpoint.outbound_previous_secret,
            endpoint.outbound_previous_secret_expires_at,
            now,
        )
    )
    headers = {
        "Content-Type": "application/json",
        "X-HookPilot-Delivery-Id": str(event.id),
        "X-HookPilot-Event-Type": event.event_type,
        "X-HookPilot-Timestamp": str(timestamp),
        "X-HookPilot-Signature": signature,
    }
    return body_bytes, headers


async def process_due_deliveries(
    session: AsyncSession,
    *,
    transport: DeliveryTransport | None = None,
    limit: int = 50,
    now: datetime | None = None,
    timeout_seconds: float = 5.0,
) -> DeliveryBatchSummary:
    """Process due pending/retrying webhook events with retries, circuit breaker, and DLQ."""
    current_time = as_utc(now) if now is not None else utc_now()
    active_transport = transport if transport is not None else HttpDeliveryTransport()

    stmt = (
        select(WebhookEvent)
        .where(
            WebhookEvent.status.in_(["pending", "retrying"]),
            WebhookEvent.next_attempt_at.is_not(None),
            WebhookEvent.next_attempt_at <= current_time,
        )
        .order_by(WebhookEvent.next_attempt_at.asc())
        .limit(limit)
    )

    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    events = list((await session.execute(stmt)).scalars().all())

    processed = 0
    delivered = 0
    retrying = 0
    dead_lettered = 0
    skipped_circuit_open = 0

    for event in events:
        endpoint = await session.get(Endpoint, event.endpoint_id)
        if endpoint is None or not endpoint.is_active:
            continue

        processed += 1
        allow, next_circuit_state = evaluate_circuit_before_delivery(
            state=endpoint.circuit_state,
            opened_at=endpoint.circuit_opened_at,
            recovery_seconds=endpoint.circuit_recovery_seconds,
            now=current_time,
        )

        if not allow:
            opened_at = (
                as_utc(endpoint.circuit_opened_at)
                if endpoint.circuit_opened_at is not None
                else current_time
            )
            event.status = "retrying"
            event.last_error = "Circuit breaker is open"
            event.next_attempt_at = opened_at + timedelta(
                seconds=endpoint.circuit_recovery_seconds
            )
            event.updated_at = current_time
            session.add(
                DeliveryAttempt(
                    event_id=event.id,
                    endpoint_id=endpoint.id,
                    attempt_number=event.attempt_count + 1,
                    outcome="circuit_open",
                    http_status=None,
                    latency_ms=0.0,
                    response_excerpt=None,
                    error_message="Circuit breaker is open",
                    created_at=current_time,
                )
            )
            skipped_circuit_open += 1
            continue

        endpoint.circuit_state = next_circuit_state
        raw_body, outbound_headers = _build_outbound_request(event, endpoint, current_time)
        result = await active_transport.send(
            url=endpoint.target_url,
            raw_body=raw_body,
            headers=outbound_headers,
            timeout_seconds=timeout_seconds,
        )

        next_attempt_num = event.attempt_count + 1
        event.attempt_count = next_attempt_num
        event.last_status_code = result.http_status
        event.updated_at = current_time

        session.add(
            DeliveryAttempt(
                event_id=event.id,
                endpoint_id=endpoint.id,
                attempt_number=next_attempt_num,
                outcome=result.outcome,
                http_status=result.http_status,
                latency_ms=result.latency_ms,
                response_excerpt=result.response_excerpt,
                error_message=result.error_message,
                created_at=current_time,
            )
        )

        if result.succeeded:
            event.status = "delivered"
            event.delivered_at = current_time
            event.next_attempt_at = None
            event.last_error = None
            state, failures, next_opened_at = record_delivery_success()
            endpoint.circuit_state = state
            endpoint.consecutive_failures = failures
            endpoint.circuit_opened_at = next_opened_at
            endpoint.updated_at = current_time
            delivered += 1
        else:
            event.last_error = result.error_message
            state, failures, next_opened_at = record_delivery_failure(
                state=endpoint.circuit_state,
                consecutive_failures=endpoint.consecutive_failures,
                threshold=endpoint.circuit_failure_threshold,
                now=current_time,
            )
            endpoint.circuit_state = state
            endpoint.consecutive_failures = failures
            if next_opened_at is not None:
                endpoint.circuit_opened_at = next_opened_at
            endpoint.updated_at = current_time

            if event.attempt_count >= endpoint.max_retries:
                event.status = "dead_letter"
                event.dead_lettered_at = current_time
                event.next_attempt_at = None
                dead_lettered += 1
            else:
                delay_seconds = compute_retry_delay_seconds(event.attempt_count)
                event.status = "retrying"
                event.next_attempt_at = current_time + timedelta(seconds=delay_seconds)
                retrying += 1

    await session.commit()
    if processed > 0:
        event_bus.publish(
            "delivery_updated",
            {
                "processed": processed,
                "delivered": delivered,
                "retrying": retrying,
                "dead_lettered": dead_lettered,
                "skipped_circuit_open": skipped_circuit_open,
            },
        )
    return DeliveryBatchSummary(
        processed=processed,
        delivered=delivered,
        retrying=retrying,
        dead_lettered=dead_lettered,
        skipped_circuit_open=skipped_circuit_open,
    )


def _reset_event_for_replay(event: WebhookEvent, now: datetime) -> None:
    event.status = "pending"
    event.attempt_count = 0
    event.next_attempt_at = now
    event.dead_lettered_at = None
    event.last_error = None
    event.last_status_code = None
    event.updated_at = now


async def _reset_endpoints_circuit(
    session: AsyncSession,
    endpoint_ids: set[uuid.UUID],
    now: datetime,
) -> None:
    if not endpoint_ids:
        return
    stmt = select(Endpoint).where(Endpoint.id.in_(endpoint_ids))
    endpoints = list((await session.execute(stmt)).scalars().all())
    for endpoint in endpoints:
        endpoint.circuit_state = "closed"
        endpoint.consecutive_failures = 0
        endpoint.circuit_opened_at = None
        endpoint.updated_at = now


async def replay_dead_letter_event(
    session: AsyncSession,
    event_id: uuid.UUID,
    *,
    reset_circuit: bool = False,
    now: datetime | None = None,
) -> WebhookEvent | None:
    """Reset a single dead_letter event back to pending for replay."""
    current_time = as_utc(now) if now is not None else utc_now()
    stmt = select(WebhookEvent).where(
        WebhookEvent.id == event_id,
        WebhookEvent.status == "dead_letter",
    )
    event = (await session.execute(stmt)).scalar_one_or_none()
    if event is None:
        return None

    _reset_event_for_replay(event, current_time)
    if reset_circuit:
        await _reset_endpoints_circuit(session, {event.endpoint_id}, current_time)

    await session.commit()
    await session.refresh(event)
    event_bus.publish("dlq_replayed", {"replayed_count": 1, "event_ids": [str(event.id)]})
    return event


async def replay_dead_letter_batch(
    session: AsyncSession,
    *,
    endpoint_id: uuid.UUID | None = None,
    event_ids: list[uuid.UUID] | None = None,
    limit: int = 50,
    reset_circuit: bool = False,
    now: datetime | None = None,
) -> list[WebhookEvent]:
    """Reset a filtered batch of dead_letter events back to pending for replay."""
    current_time = as_utc(now) if now is not None else utc_now()
    stmt = select(WebhookEvent).where(WebhookEvent.status == "dead_letter")
    if endpoint_id is not None:
        stmt = stmt.where(WebhookEvent.endpoint_id == endpoint_id)
    if event_ids:
        stmt = stmt.where(WebhookEvent.id.in_(event_ids))
    stmt = stmt.order_by(WebhookEvent.dead_lettered_at.asc()).limit(limit)

    events = list((await session.execute(stmt)).scalars().all())
    if not events:
        return []

    endpoint_ids: set[uuid.UUID] = set()
    for event in events:
        _reset_event_for_replay(event, current_time)
        endpoint_ids.add(event.endpoint_id)

    if reset_circuit:
        await _reset_endpoints_circuit(session, endpoint_ids, current_time)

    replayed_ids = [str(event.id) for event in events]
    await session.commit()
    event_bus.publish(
        "dlq_replayed",
        {"replayed_count": len(replayed_ids), "event_ids": replayed_ids},
    )
    return events
