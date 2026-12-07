# Spec 0002: Fase 2 — Schema Drift Detector, Live SSE Stream, SLA Telemetry & Control Plane UI

- **Status:** Accepted
- **Date:** 2026-12-06
- **Owner:** HookPilot Full-Stack

---

## 1. Problem & User Workflow

Once webhooks are ingested and delivered reliably (Fase 1), Product Engineers and FDEs need real-time visibility into **silent payload mutations** (schema drift), **delivery latency SLAs**, and **one-click operational recovery** without touching raw SQL or terminal logs.

**End-to-End Workflow:**
1. First accepted webhook for `(endpoint_id, event_type)` automatically establishes a deterministic JSON Schema baseline (`EndpointSchemaBaseline`).
2. Subsequent accepted webhooks are structurally diffed against the baseline:
   - `type_changed` or `removed` fields trigger a **`breaking`** `SchemaDriftAlert`.
   - `added` fields trigger an **`additive`** `SchemaDriftAlert`.
3. Every ingestion, drift alert, delivery update, and DLQ replay publishes an event on the in-process `EventBus` streamed via `GET /api/v1/stream/events` (SSE).
4. The Next.js Control Plane UI displays:
   - Live SLA KPIs (Success Rate %, Latency p50/p95 ms, Open Drift Alerts, DLQ count) and per-endpoint circuit breaker health.
   - Live Event Stream with expandable Event Inspector (payload JSON, headers, delivery attempt timeline).
   - Schema Drift diff panel with Human-in-the-Loop **Acknowledge** and **Accept as New Baseline** controls.
   - Dead Letter Queue panel with **One-Click Replay** and **Batch Replay** (+ optional circuit breaker reset).
   - Built-in **Run Chaos Simulation** button for instant live demos.

---

## 2. Data Model & API Contracts

### New Tables
- **`endpoint_schema_baselines`**: `id`, `endpoint_id`, `event_type`, `inferred_schema` (`JSON`/`JSONB`), `sample_count`, `created_at`, `updated_at` (`UNIQUE(endpoint_id, event_type)`).
- **`schema_drift_alerts`**: `id`, `endpoint_id`, `event_id`, `event_type`, `severity` (`breaking|additive`), `diffs` (`JSON`/`JSONB`), `status` (`open|acknowledged|baseline_updated`), `created_at`, `resolved_at`.

### New REST & Streaming Endpoints (`/api/v1`)
- `GET /drift/alerts` (`listDriftAlerts`)
- `POST /drift/alerts/{alert_id}/acknowledge` (`acknowledgeDriftAlert`)
- `POST /drift/alerts/{alert_id}/accept-baseline` (`acceptDriftBaseline`)
- `GET /telemetry/overview` (`getTelemetryOverview`)
- `GET /stream/events` (`streamEvents` — `text/event-stream`)

---

## 3. Hard Invariants

1. **Deterministic Type Inference:** `bool` is always classified as `"boolean"` before `int` (`"integer"`).
2. **Bounded SSE Memory:** Each subscriber uses a bounded `asyncio.Queue(maxsize=100)` removed in `finally:` on disconnect; the browser `EventSource` is always closed on React unmount.
3. **Zero-Drift Frontend Contract:** All Control Plane UI components consume `@hookpilot/api-client` types exclusively — zero hand-written backend DTOs.

---

## 4. Autonomy vs. Human-in-the-Loop Boundaries

- **Autonomous:** Baseline creation on first event, drift classification (`breaking` vs `additive`), SLA percentile calculation, live SSE broadcast.
- **Human-in-the-Loop:** Acknowledging drift alerts, promoting a mutated schema to the new baseline (`acceptDriftBaseline`), resetting open circuits, and replaying DLQ events.

---

## 5. Deterministic Verification Oracles

- `pytest` tests for schema inference, `type_changed`/`removed`/`added` drift alerts, `acknowledge` & `accept-baseline` lifecycle, SLA telemetry percentiles, and `EventBus` subscriber cleanup.
- `./scripts/verify.sh` passing all 7 gates (including OpenAPI → TS sync & `next build`).
- Closed-loop Browser QA verifying live `Healthy` probe, **Run Chaos Simulation**, Live Event Stream update, Schema Drift `amount_cents` (`integer -> string`) diff rendering, Human-in-the-Loop drift action, and zero console/network errors.
