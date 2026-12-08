# Spec 0005: Per-event delivery claim with a lease

- **Status:** Proposed
- **Date:** 2026-12-07
- **Issue:** #4

---

## 1. Problem & User Workflow

`process_due_deliveries` (`apps/api/src/hookpilot/services/delivery.py`) selects up to `limit` due events `FOR UPDATE SKIP LOCKED`, sends each one over HTTP (5 s timeout) and commits once after the last send. Two consequences:

- A transaction and its row locks stay open across up to `limit × timeout` seconds of network I/O (about 250 s at the defaults).
- If the process dies mid-batch, nothing is committed: every `DeliveryAttempt` of the batch is lost, and events that the target already accepted are sent again on the next pass.

After this change each event goes through three short steps, each in its own transaction, and no transaction is open while a request is on the wire:

1. **Claim.** Pick one due event, mark it `in_flight` with a lease, commit.
2. **Send.** Build the signed request and call the transport. No transaction is open.
3. **Record.** Write the `DeliveryAttempt`, move the event to its next state, update the endpoint's circuit breaker, commit.

The loop repeats until `limit` events have been claimed or none is due. A worker that dies between claim and record leaves the event `in_flight`; once the lease expires, any worker reclaims it.

Callers do not change: the background worker, `POST /api/v1/deliveries/process` (`processDeliveries`) and the chaos simulator keep calling `process_due_deliveries(session, ...)` and get the same `DeliveryBatchSummary`.

---

## 2. Data Model & API Contracts

### State machine (`webhook_events.status`)

```text
pending ──claim──▶ in_flight ──record: 2xx──────────────▶ delivered
retrying ─claim─▶ in_flight ──record: failure, retries left ─▶ retrying
                  in_flight ──record: failure, retries spent ─▶ dead_letter
                  in_flight ──lease expired, reclaimed──▶ in_flight   (new lease, new attempt)
                  in_flight ──lease expired, retries spent──▶ dead_letter
pending/retrying ──claim refused: circuit open──▶ retrying   (unchanged from today)
dead_letter ──replay (human)──▶ pending                      (unchanged from today)
```

- **Due** means `status IN ('pending', 'retrying') AND next_attempt_at <= now`, or `status = 'in_flight' AND lease_expires_at <= now`.
- `in_flight` is never set outside the claim step and never left except by the record step or a reclaim.
- `delivered` and `dead_letter` keep `lease_expires_at = NULL`.

### Migration `0004_delivery_lease`

`down_revision = "0003_outbound_signing_secret"`. It depends on the migration from spec 0004 (issue #2) landing first; if the order changes, renumber so Alembic keeps a single head.

- Add `webhook_events.lease_expires_at TIMESTAMPTZ NULL`.
- Add index `ix_webhook_events_lease_expires_at` on `lease_expires_at`. The claim query reads it only for `in_flight` rows; on PostgreSQL the index is partial (`WHERE status = 'in_flight'`), on SQLite it is a plain index.
- No backfill: no row is `in_flight` before the migration. Downgrade drops the index and the column; it refuses to run while any row is `in_flight` (it raises with the count), so a downgrade cannot strand events in a state the old code ignores.

### Fencing with `attempt_count`

The claim step increments `attempt_count` and keeps the new value as the claim's **attempt number**. The record step updates the event only if it is still the claim's:

```sql
UPDATE webhook_events SET ...
WHERE id = :id AND status = 'in_flight' AND attempt_count = :attempt_number
```

A worker whose lease expired and whose event was reclaimed (which incremented `attempt_count` again) matches zero rows. That worker still inserts its `DeliveryAttempt`, since the request was really sent, but does not change the event or the circuit breaker, and logs a warning with the event id and both attempt numbers. No extra column is needed for the fence.

### API contract

- `EventStatus` (`apps/api/src/hookpilot/schemas/event.py`) replaces `"delivering"` with `"in_flight"`. `"delivering"` is in the enum today but nothing writes it.
- `AttemptOutcome` gains `"lease_expired"` (see §3.4).
- `WebhookEventRead` (and so `WebhookEventDetail`) gains `lease_expires_at: datetime | None`, next to `next_attempt_at`.
- No route, `operation_id` or request model changes. `npm run contract:sync` regenerates `packages/api-client` for the new field and the two enum changes; `apps/web` needs no code change (its status filter lists only the states it shows).

### Settings

- `delivery_lease_seconds: float = 30.0` in `Settings`, passed to `process_due_deliveries(..., lease_seconds=...)` by the background worker and `processDeliveries`, which already pass `delivery_timeout_seconds`. The chaos simulator passes neither and uses the defaults.

---

## 3. Hard Invariants

### 3.1 No transaction spans an outbound call

The session has no open transaction when `transport.send` is called. Claim and record each begin and commit their own transaction. On PostgreSQL the claim uses `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1` and releases the lock at its commit; on SQLite (single connection in tests) the claim is a compare-and-set `UPDATE ... WHERE id = :id AND <still due>` whose row count must be 1.

### 3.2 Each attempt is durable before the next one starts

The record step for event *n* commits before the claim step for event *n+1* begins. A crash loses at most the one attempt whose request was on the wire, and that attempt is accounted for by the lease (§3.4).

### 3.3 Lease length

- Default `delivery_lease_seconds = 30` with `delivery_timeout_seconds = 5`.
- `process_due_deliveries` raises `ValueError` if `lease_seconds < timeout_seconds + 10`. The 10 s margin covers building the request, the record transaction and clock skew between workers. A lease shorter than one send would let a second worker reclaim an event that is still being delivered.
- The lease covers one event, not the batch: since claims are per event, the lease never has to grow with `limit`.
- All lease times come from the `now` passed to `process_due_deliveries` (or `utc_now()`), as `next_attempt_at` does today, so tests stay deterministic.

### 3.4 Expired leases return to the queue and count as an attempt

When the claim step picks an `in_flight` event whose `lease_expires_at <= now`:

1. It inserts a `DeliveryAttempt` for the lost attempt: `attempt_number = attempt_count` (the old claim's number), `outcome = "lease_expired"`, `http_status = NULL`, `latency_ms = 0`, `error_message = "Lease expired before the result was recorded"`.
2. If `attempt_count >= endpoint.max_retries`, the event moves to `dead_letter` (with `dead_lettered_at = now`, `lease_expires_at = NULL`) and is not sent. Otherwise it is claimed as usual: `attempt_count + 1`, new lease.

The lost attempt counts toward `max_retries` because the request may have reached the target, and because an event that crashes the worker every time must end in the DLQ rather than loop. Reclaim is at-least-once: the target may receive the same `X-HookPilot-Delivery-Id` twice, which is the existing contract for retries.

### 3.5 Circuit breaker

- **Open, not recovered.** Evaluated in the claim transaction. The event is not claimed; it moves to `retrying` with `next_attempt_at = circuit_opened_at + circuit_recovery_seconds` and a `circuit_open` attempt that does not increment `attempt_count`, as today.
- **Lease expiry does not touch the breaker.** It is a HookPilot failure, not the endpoint's; `consecutive_failures` is unchanged.
- **Record updates the endpoint under a row lock.** The record transaction locks the endpoint row (`SELECT ... FOR UPDATE` on PostgreSQL) before applying `record_delivery_success` or `record_delivery_failure`, so two workers recording for the same endpoint cannot lose an increment of `consecutive_failures`. Lock order is always event, then endpoint.
- **Half-open allows one probe at a time.** The `open → half_open` transition and the probe claim happen in the same claim transaction, with the endpoint row locked. While the endpoint is `half_open` and another of its events is `in_flight` with an unexpired lease, a claim for that endpoint is refused exactly like an open circuit. Today a half-open endpoint lets the whole batch through; this matters once claims are short and several workers run.

### 3.6 Errors from the transport are not swallowed

`DeliveryTransport.send` returns a `DeliveryResult` for HTTP errors and timeouts. Any other exception propagates out of `process_due_deliveries` after the events already recorded are committed. The event being sent stays `in_flight` and is recovered by §3.4. How the worker loop logs that exception is handled by issue #5.

---

## 4. Autonomy vs. Human-in-the-Loop Boundaries

- **Autonomous:** claiming, lease expiry and reclaim, recording `lease_expired` attempts, dead-lettering an event whose retries are spent by expired leases, circuit-breaker transitions including the single half-open probe.
- **Human-in-the-Loop:** unchanged. Replaying DLQ events and resetting a circuit stay manual. A human chooses `delivery_lease_seconds` per deployment; the code only enforces the lower bound in §3.3.
- **Out of scope:** a unique constraint on `delivery_attempts (event_id, attempt_number)` (blocked by `circuit_open` attempts sharing a number), parallel sends within one worker, and showing lease state in the UI.

---

## 5. Deterministic Verification Oracles

Tests in `apps/api/tests/test_delivery_and_dlq.py`, run on SQLite and, where marked, on PostgreSQL via `TEST_DATABASE_URL` (the `api-postgres` CI job).

1. **Crash mid-batch (issue #4).** Three due events; a transport that succeeds on the 1st call and raises on the 2nd. `process_due_deliveries` raises. Afterwards: event 1 is `delivered` with one `succeeded` attempt; event 2 is `in_flight` with `attempt_count = 1`, `lease_expires_at = now + lease` and no attempt row; event 3 is `pending` with `attempt_count = 0`.
2. **Reclaim.** Continuing test 1, a pass at `now + lease + 1s` with a healthy transport: event 2 has a `lease_expired` attempt numbered 1 and a `succeeded` attempt numbered 2, status `delivered`; event 3 is `delivered`.
3. **Reclaim exhausts retries.** An `in_flight` event with an expired lease and `attempt_count = max_retries` moves to `dead_letter` with a `lease_expired` attempt, and the transport is not called.
4. **Unexpired lease is skipped.** An `in_flight` event with `lease_expires_at > now` is not claimed and the transport is not called.
5. **No transaction during send.** A transport that asserts `not session.in_transaction()` when called (the test passes the session in) succeeds for a batch of three events.
6. **Stale record is fenced.** Claim an event, then simulate a reclaim by another worker (increment `attempt_count`, new lease); the first worker's record step leaves the event and endpoint unchanged and inserts its attempt row.
7. **Lease bound.** `lease_seconds = timeout_seconds + 9` raises `ValueError` before any claim.
8. **Existing tests keep passing unchanged**, including `test_circuit_breaker_opens_probes_half_open_and_closes` and, on PostgreSQL, `test_concurrent_workers_never_deliver_an_event_twice`.
9. **Half-open single probe (PostgreSQL).** Endpoint in `half_open` (recovery elapsed), two due events, two concurrent workers with a slow transport: exactly one request is sent while the probe is in flight.
10. **Migration.** `alembic heads` shows a single head, `0004_delivery_lease`. `alembic upgrade head` then `downgrade 0003_outbound_signing_secret` on an empty database succeeds; the downgrade with an `in_flight` row raises.
11. `npm run contract:sync` produces the `lease_expires_at` field and the `in_flight` and `lease_expired` enum values, and `./scripts/verify.sh` passes.
