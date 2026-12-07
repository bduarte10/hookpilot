# Spec 0001: Fase 1 — FDE Backend Core (Ingestion, HMAC, Idempotency, Retries, Circuit Breaker & DLQ)

- **Status:** Accepted
- **Date:** 2026-12-06
- **Owner:** HookPilot API

---

## 1. Problem & User Workflow

Forward Deployed Engineers integrating customer systems (ERPs, payment gateways, CRMs) repeatedly face five failure modes:
1. Unverified or spoofed webhook payloads and replay attacks.
2. Duplicate deliveries causing double-writes under network retries or concurrent spikes.
3. Downstream destination outages exhausting worker capacity or dropping events silently.
4. No structured Dead Letter Queue (DLQ) inspection or safe replay workflow after fixing an integration bug.
5. No deterministic local chaos simulator to test edge cases without external third-party accounts.

**End-to-End Workflow:**
1. Operator registers an integration endpoint (`POST /api/v1/endpoints`), receiving a signing secret (`whsec_...`) once.
2. Producer sends signed webhooks to `POST /api/v1/ingest/{endpoint_slug}` with `X-HookPilot-Timestamp`, `X-HookPilot-Signature`, and `X-Idempotency-Key`.
3. HookPilot verifies HMAC-SHA256 + timestamp window, enforces database-level deduplication, and persists the event as `pending`.
4. The delivery worker (background lifespan task or explicit `POST /api/v1/deliveries/process`) dispatches due events, tracks per-attempt latency/status in `delivery_attempts`, schedules exponential backoff with jitter on failure, trips the per-endpoint circuit breaker on sustained failures, and moves exhausted events to `dead_letter`.
5. Operator inspects events/DLQ (`GET /api/v1/events`, `GET /api/v1/dlq`), triggers one-click or batch replay (`POST /api/v1/dlq/{event_id}/replay`, `POST /api/v1/dlq/replay`), or exercises the built-in chaos simulator (`POST /api/v1/simulator/run`).

---

## 2. Data Model & API Contracts

### Tables (PostgreSQL 16 + Portable SQLAlchemy 2.0 Types)

- **`endpoints`**: `id`, `name`, `slug` (unique), `target_url`, `signing_secret`, `previous_secret`, `previous_secret_expires_at`, `is_active`, `max_retries`, `circuit_state` (`closed|open|half_open`), `consecutive_failures`, `circuit_opened_at`, `circuit_failure_threshold`, `circuit_recovery_seconds`, `created_at`, `updated_at`.
- **`webhook_events`**: `id`, `endpoint_id` (FK -> `endpoints.id`), `idempotency_key`, `event_type`, `payload` (`JSON`/`JSONB`), `headers` (`JSON`/`JSONB`), `signature_valid`, `status` (`pending|delivering|delivered|retrying|dead_letter`), `attempt_count`, `next_attempt_at`, `last_error`, `last_status_code`, `delivered_at`, `dead_lettered_at`, `created_at`, `updated_at`.
  - Unique constraint: `UNIQUE(endpoint_id, idempotency_key)` (`uq_webhook_events_endpoint_idempotency`).
- **`delivery_attempts`**: `id`, `event_id` (FK -> `webhook_events.id`), `endpoint_id` (FK -> `endpoints.id`), `attempt_number`, `outcome` (`succeeded|failed|circuit_open|timeout`), `http_status`, `latency_ms`, `response_excerpt`, `error_message`, `created_at`.

### REST Endpoints (`/api/v1`)

| Operation ID | Method & Path | Purpose |
| :--- | :--- | :--- |
| `createEndpoint` | `POST /endpoints` | Register endpoint; returns raw `signing_secret` once |
| `listEndpoints` | `GET /endpoints` | List endpoints with masked `secret_preview` |
| `getEndpoint` | `GET /endpoints/{endpoint_id}` | Fetch endpoint details with masked `secret_preview` |
| `updateEndpoint` | `PATCH /endpoints/{endpoint_id}` | Update URL, active state, retry/circuit thresholds |
| `rotateEndpointSecret` | `POST /endpoints/{endpoint_id}/rotate-secret` | Rotate signing secret with configurable grace period |
| `resetEndpointCircuit` | `POST /endpoints/{endpoint_id}/reset-circuit` | Manually close an open circuit breaker |
| `ingestWebhook` | `POST /ingest/{endpoint_slug}` | Verify HMAC + timestamp, enforce idempotency (`202` new / `200` dup) |
| `listEvents` | `GET /events` | Filterable list of ingested webhook events |
| `getEvent` | `GET /events/{event_id}` | Event detail with ordered `delivery_attempts` |
| `processDeliveries` | `POST /deliveries/process` | Deterministically process due deliveries (useful for CLI/tests/ops) |
| `listDeadLetterEvents` | `GET /dlq` | List `dead_letter` events |
| `replayDeadLetterEvent` | `POST /dlq/{event_id}/replay` | Reset a dead-letter event to `pending` (optional circuit reset) |
| `replayDeadLetterBatch` | `POST /dlq/replay` | Batch replay by `endpoint_id` or `event_ids` |
| `runChaosSimulation` | `POST /simulator/run` | Execute chaotic webhook scenarios through real ingestion/delivery |

---

## 3. Hard Invariants

1. **Constant-Time HMAC & Anti-Replay:**
   - Signature format: `v1=<hex(HMAC-SHA256(secret, "{timestamp}.{raw_body}"))>`.
   - Verified via `hmac.compare_digest` over exact raw request bytes.
   - Timestamp tolerance defaults to `±300s`; stale/future or malformed timestamps return `401`.
   - During secret rotation grace period (`now < previous_secret_expires_at`), both `signing_secret` and `previous_secret` are accepted; after expiry, `previous_secret` is rejected.
   - Raw `signing_secret` is never returned on `GET` endpoints (only masked `secret_preview`).
2. **Database-Enforced Idempotency:**
   - Duplicate `(endpoint_id, idempotency_key)` inserts are prevented at the database constraint layer (`IntegrityError` caught -> rollback -> return existing event with `deduplicated=True` and HTTP `200`).
3. **Bounded Exponential Backoff with Jitter:**
   - `raw = min(max_seconds, base_seconds * 2^(attempt_number - 1))` with uniform jitter in `[1 - jitter_ratio, 1 + jitter_ratio]`, clamped to `[0.1, max_seconds]`.
4. **Circuit Breaker State Machine:**
   - `closed` -> `open` when `consecutive_failures >= circuit_failure_threshold`.
   - `open` skips outbound HTTP requests (records `outcome="circuit_open"` without burning retry attempts) until `elapsed >= circuit_recovery_seconds`, then transitions to `half_open`.
   - `half_open` allows a probe request: success -> `closed` (`consecutive_failures = 0`); failure -> `open` (`circuit_opened_at = now`).

---

## 4. Autonomy vs. Human-in-the-Loop Boundaries

- **Autonomous:** Signature verification, timestamp rejection, idempotent deduplication, exponential backoff scheduling, circuit breaker tripping/probing, moving exhausted events to `dead_letter`.
- **Human-in-the-Loop:** Secret rotation (`rotateEndpointSecret`), manual circuit reset (`resetEndpointCircuit`), and single/batch DLQ replay (`replayDeadLetterEvent`, `replayDeadLetterBatch`).

---

## 5. Deterministic Verification Oracles

- `pytest` suite using file-backed `sqlite+aiosqlite` covering:
  - Endpoint CRUD, masked previews, secret rotation grace period & expiry.
  - Valid HMAC, tampered body, invalid signature, stale timestamp, missing idempotency key.
  - 10-way concurrent `asyncio.gather` race on identical `X-Idempotency-Key` producing 1x `202` + 9x `200` and 1 DB row.
  - Backoff bounds, `sim://ok` delivery, `sim://fail-500` retries to `dead_letter`, circuit breaker `closed -> open -> half_open -> closed`, and single/batch DLQ replay.
  - Chaos simulator covering `valid`, `duplicate`, `bad_signature`, `stale_timestamp`, `schema_mutated`.
- `./scripts/verify.sh` passes all 7 gates (`ruff`, `mypy --strict`, `pytest`, OpenAPI/TS contract zero-drift, hook self-tests, `@hookpilot/api-client` typecheck, `@hookpilot/web` typecheck + production build).
