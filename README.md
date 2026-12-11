# HookPilot

[![CI](https://github.com/bduarte10/hookpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/bduarte10/hookpilot/actions/workflows/ci.yml)

**Customer Integration & Webhook Control Plane — Built 100% Agentically with a Production Engineering Harness in Google Antigravity.**

HookPilot solves a classic **Product Engineering & Forward Deployed Engineering (FDE)** problem: keeping customer webhook integrations reliable, observable, secure, and recoverable when third-party payloads mutate silently or downstream services fail.

At the same time, this repository is a **reference architecture for Agentic Software Engineering** — demonstrating how to move past ad-hoc *"vibe coding"* by designing deterministic **Specs, ADRs, Zero-Drift OpenAPI → TypeScript Codegen, Lifecycle Hooks, an interactive Antigravity MCP App, Multi-Agent Parallel Review Workflows, Closed-Loop Browser QA, and an 8-Gate Verification Pipeline**.

> **Reviewing this repo for an interview?** Jump to the 5-minute walkthrough in [`docs/INTERVIEW_DEMO.md`](docs/INTERVIEW_DEMO.md) and the real agent failure post-mortems in [`docs/HARNESS_EVOLUTION.md`](docs/HARNESS_EVOLUTION.md).

---

## Table of Contents

1. [What Problem Does HookPilot Solve?](#1-what-problem-does-hookpilot-solve)
2. [When to Use HookPilot (and When Not To)](#2-when-to-use-hookpilot-and-when-not-to)
3. [System Architecture](#3-system-architecture)
4. [Core Product & FDE Features](#4-core-product--fde-features)
5. [The 100% Agentic Engineering Harness](#5-the-100-agentic-engineering-harness)
6. [Quickstart & Installation](#6-quickstart--installation)
7. [How to Use HookPilot (Step-by-Step)](#7-how-to-use-hookpilot-step-by-step)
8. [Using the Antigravity Plugin, MCP App & Multi-Agent Workflow](#8-using-the-antigravity-plugin-mcp-app--multi-agent-workflow)
9. [API Reference](#9-api-reference)
10. [The 8-Gate Verification Pipeline](#10-the-8-gate-verification-pipeline)
11. [Repository Structure & Documentation](#11-repository-structure--documentation)

---

## 1. What Problem Does HookPilot Solve?

Every B2B SaaS, fintech, or enterprise integration eventually runs into the same five webhook failures in production:

1. **Spoofed or replayed webhooks:** Inconsistent HMAC verification, non-constant-time signature checks, or missing replay windows.
2. **Duplicate deliveries under retries or spikes:** Upstream providers retry on slow responses, triggering double-writes when deduplication is only done in memory.
3. **Silent Schema Drift:** A customer updates their ERP/CRM or billing system and changes `amount_cents` from `integer` to `"49.00"` (or drops a field) without warning — silently breaking downstream parsers.
4. **Cascading downstream outages:** When a destination starts returning `500`s or timing out, naive retry loops hammer the failing server or drop events permanently.
5. **Painful operational recovery:** Engineers end up SSHing into databases or writing throwaway scripts to inspect dead-lettered payloads, reset breakers, and replay failed deliveries.

**HookPilot** puts a typed, observable **Control Plane** in front of those integrations — combining cryptographic ingestion, database-enforced idempotency, resilient delivery with circuit breakers, automatic JSON Schema drift detection, and one-click Human-in-the-Loop operational recovery.

---

## 2. When to Use HookPilot (and When Not To)

### Ideal Use Cases
- **B2B Customer Integrations (FDE / Solutions Engineering):** Onboarding multiple enterprise customers whose webhook endpoints, secrets, and payload schemas evolve independently.
- **Webhook Reliability Gateway:** Protecting internal services from noisy external webhook producers with strict HMAC validation, replay protection, and PostgreSQL-backed idempotency.
- **Schema Governance for Event-Driven Pipelines:** Catching breaking payload changes (`type_changed`, `removed`) the moment they arrive, before silent data corruption propagates downstream.
- **Operational Visibility & Recovery:** Giving support/product/FDE teams a live UI to inspect payloads, review delivery latency (`p50`/`p95`), and safely replay Dead Letter Queue (DLQ) events after deploying a fix.
- **Agentic Engineering Blueprint:** Adopting a concrete, tested template for building polyglot (`TypeScript` + `Python`) applications with autonomous agents under strict deterministic guardrails.

### When NOT to Use HookPilot
- **Ultra-high-throughput raw log/telemetry streaming (100k+ events/sec):** Use Kafka, Redpanda, or Pulsar for high-volume event streaming rather than a relational PostgreSQL webhook control plane.
- **Synchronous request/response RPC:** HookPilot is designed for asynchronous webhook ingestion (`202 Accepted`) and resilient background delivery.
- **Zero-dependency single-endpoint prototypes:** If you only receive one low-stakes webhook from a single provider with no replay or drift requirements, a direct route handler is simpler.

---

## 3. System Architecture

```mermaid
flowchart LR
    P["Customer / External Producers"] -->|"POST /api/v1/ingest/{slug}\nHMAC-SHA256 + Timestamp + X-Idempotency-Key"| API["FastAPI Backend (Python 3.13)"]

    subgraph Core["HookPilot Control Plane Backend (apps/api)"]
        API --> HMAC["HMAC & Anti-Replay\n(hmac.compare_digest, ±300s)"]
        HMAC --> IDEM["Idempotent Ingestion\nUNIQUE(endpoint_id, idempotency_key)"]
        IDEM --> DRIFT["Schema Drift Engine\nJSON Schema Inference & Diff"]
        IDEM --> DB[("PostgreSQL 16\n(or SQLite for local demos)")]
        DRIFT --> DB
        DB --> WORKER["Async Delivery Worker\nBackoff + Jitter + Circuit Breaker + DLQ"]
        API --> BUS["Bounded Async EventBus"]
        WORKER --> BUS
    end

    WORKER -->|"Canonical Signed Bytes\n(HTTP or sim:// chaos targets)"| DEST["Customer Destinations"]
    BUS -->|"SSE /api/v1/stream/events"| WEB["Next.js 15 Control Plane UI\n(apps/web)"]
    API -->|"OpenAPI JSON -> schema.d.ts"| SDK["@hookpilot/api-client"]
    SDK --> WEB
    SDK --> MCP["Antigravity MCP Server + MCP App\n(packages/mcp-server)"]
    MCP --> AGY["Google Antigravity\nSide Pane / Sidebar"]
```

### Tech Stack
| Layer | Technology | Why |
| :--- | :--- | :--- |
| **Backend API** | Python 3.13 (`uv`), FastAPI, Pydantic v2, SQLAlchemy 2.0 Async, Alembic | Strict typing (`mypy --strict`), native OpenAPI generation, clean async I/O, and ideal fit for AI/FDE ecosystems. |
| **Database** | PostgreSQL 16 (`asyncpg`) + portable SQLite (`aiosqlite`) | Production-grade constraints (`UNIQUE`, `JSONB`, `FOR UPDATE SKIP LOCKED`) with zero-Docker SQLite support for instant local demos and sandboxed tests. |
| **Shared Contract** | `openapi-typescript` + `openapi-fetch` (`@hookpilot/api-client`) | Single source of truth from FastAPI OpenAPI to strict TypeScript across both `apps/web` and `packages/mcp-server`. |
| **Frontend UI** | Next.js 15 App Router, React 19, TypeScript strict, Tailwind CSS v4 | Fast, responsive DevTools Control Plane with real-time SSE streaming and zero hand-written backend DTOs. |
| **Agentic Tooling** | Antigravity Plugin (Rules, Skills, Hooks, MCP App) + Python `run_workflow` | Portable engineering guardrails, interactive side-pane observability, and parallel multi-agent PR review. |

---

## 4. Core Product & FDE Features

- **Constant-Time HMAC & Zero-Downtime Secret Rotation**
  - Signs and verifies `v1=<hex(HMAC-SHA256(secret, "{timestamp}.{raw_body}"))>` via `hmac.compare_digest`.
  - Enforces a configurable `±300s` anti-replay timestamp window.
  - Each endpoint has two secrets: `signing_secret` (`whsec_`, held by the producer, verifies ingest) and `outbound_secret` (`whout_`, held by the destination, signs deliveries).
  - Exposes each raw secret **only once** on creation/rotation; all `GET` routes return masked previews.
  - Supports grace-period secret rotation (`POST /api/v1/endpoints/{id}/rotate-secret`) accepting both active and previous secrets until expiry.
  - Outbound rotation (`POST /api/v1/endpoints/{id}/rotate-outbound-secret`) sends two space-separated `v1=` signatures until the grace period ends; the receiver accepts either.
  - Endpoints created before migration `0003` share one secret in both directions and report `outbound_shares_inbound_secret: true` until the inbound secret is rotated.
  - Redacts sensitive inbound headers (`Authorization`, `Cookie`, `Set-Cookie`, `X-Api-Key`) before storing event metadata.
- **Database-Enforced Idempotency**
  - Enforced by `UNIQUE(endpoint_id, idempotency_key)` in PostgreSQL/SQLite — never in-memory checks.
  - Fresh events return `202 Accepted` (`deduplicated: false`); duplicate keys return `200 OK` (`deduplicated: true`) with the original `event_id`.
  - Verified under a 10-way concurrent `asyncio.gather` race test (`1x 202`, `9x 200`, `1` database row).
- **Resilient Delivery Worker, Circuit Breaker & DLQ**
  - Outbound deliveries transmit the **exact canonical JSON bytes** signed by `X-HookPilot-Signature`.
  - Bounded exponential backoff with symmetric jitter on retries.
  - Per-endpoint circuit breaker (`closed → open → half_open → closed`) skips outbound requests while open without burning retry budgets.
  - Exhausted events move to `dead_letter` with Human-in-the-Loop single (`POST /api/v1/dlq/{event_id}/replay`) and batch (`POST /api/v1/dlq/replay`) replay + optional circuit reset.
- **Automatic Schema Drift Detection**
  - Infers a deterministic JSON Schema baseline from the first accepted payload per `(endpoint_id, event_type)`.
  - Classifies structural diffs as **`breaking`** (`type_changed`, `removed`) or **`additive`** (`added`).
  - Human-in-the-Loop resolution: **Acknowledge** (keep baseline) or **Accept as Baseline** (promote new schema).
- **Built-in Chaos Simulator & `sim://` Targets**
  - Run `POST /api/v1/simulator/run` (or click **Run Chaos Simulation** in the UI) to exercise `valid`, `duplicate`, `bad_signature`, `stale_timestamp`, and `schema_mutated` scenarios end-to-end.
  - Built-in virtual delivery targets (`sim://ok`, `sim://fail-500`, `sim://timeout`, `sim://flaky?fail_rate=0.5`, `sim://slow?delay_ms=50`) let you demonstrate retries, circuit breakers, latency, and DLQ recovery completely offline.
- **Real-Time Control Plane UI & SLA Telemetry**
  - Live `EventSource` SSE stream (`/api/v1/stream/events`) with bounded subscriber queues (`maxsize=100`) and guaranteed cleanup on disconnect.
  - Global & per-endpoint SLA KPIs (`success_rate_pct`, `latency_p50_ms`, `latency_p95_ms`, open drift alerts, open circuit breakers).

---

## 5. The 100% Agentic Engineering Harness

HookPilot was developed without manual code editing by treating the repository itself as an **agentic harness**:

| Harness Primitive | Location | Purpose |
| :--- | :--- | :--- |
| **Always-On Rules** | [`AGENTS.md`](AGENTS.md) | Single source of rules for every agent: layer boundaries, spec-first delivery, HMAC/idempotency invariants, mandatory verification. Imported by `CLAUDE.md` and symlinked into the Antigravity plugin. |
| **Task Flow** | [`CONTRIBUTING.md`](CONTRIBUTING.md), [`.github/ISSUE_TEMPLATE/agent-task.yml`](.github/ISSUE_TEMPLATE/agent-task.yml) | Issue → spec PR when required → implementation PR → CI → human merge. |
| **CI** | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Runs `./scripts/verify.sh` on every push to `main` and every pull request. |
| **Progressive Skills** | [`.agents/plugins/hookpilot/skills/`](.agents/plugins/hookpilot/skills) | On-demand runbooks: `fde-spec`, `api-contract`, and `browser-qa`. |
| **Subagent Charters** | [`.agents/plugins/hookpilot/agents/`](.agents/plugins/hookpilot/agents) | Scoped roles for `api-engineer`, `ui-engineer`, and `qa-verifier`. |
| **PreToolUse Hook** | [`.agents/plugins/hookpilot/hooks/safety_guard.py`](.agents/plugins/hookpilot/hooks/safety_guard.py) (Antigravity + Claude Code via [`.claude/settings.json`](.claude/settings.json)) | Hard-denies destructive commands (`rm -rf /`, `git push --force`, `git reset --hard`, `DROP DATABASE/TABLE`). |
| **Stop Hook** | [`.agents/plugins/hookpilot/hooks/contract_drift_stop.py`](.agents/plugins/hookpilot/hooks/contract_drift_stop.py) (Antigravity + Claude Code) | Blocks an agent turn from finishing if FastAPI OpenAPI drifted from `packages/api-client/openapi.json`. |
| **Antigravity MCP App** | [`packages/mcp-server/`](packages/mcp-server) | Single-file HTML (`ui://hookpilot/control-plane.html`) opening in Antigravity's side pane or sidebar to inspect contracts, harness inventory, and live telemetry. |
| **Multi-Agent Workflow** | [`workflows/review_pr.py`](workflows/review_pr.py) *(Antigravity-only)* | Runs 4 specialist review agents in parallel with chunked unified diffs via Antigravity's `run_workflow`, independently verifies every `high`/`medium` finding, and synthesizes a merge verdict. |
| **Evolution Post-Mortems** | [`docs/HARNESS_EVOLUTION.md`](docs/HARNESS_EVOLUTION.md) | Documents real bugs caught during execution — including an outbound HMAC byte-canonicalization bug caught live by `workflows/review_pr.py` (Entry `#004`). |

---

## 6. Quickstart & Installation

### Prerequisites
- **Node.js** `22+` (`npm` workspaces — no `pnpm` required)
- **Python** `3.13` + **[`uv`](https://docs.astral.sh/uv/)**
- **Docker** *(optional — only needed for PostgreSQL 16; you can also run immediately with SQLite)*

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/bduarte10/hookpilot.git
cd hookpilot

# Install Python backend + dev tools
uv sync --directory apps/api

# Install JS/TS workspaces (web, api-client, mcp-server)
npm install
```

### 2. Sync Contract & Run All 8 Verification Gates

```bash
npm run contract:sync
./scripts/verify.sh
```

### 3. Initialize the Database

Choose either **PostgreSQL 16 (production parity)** or **SQLite (instant zero-Docker demo)**:

**Option A — PostgreSQL 16 via Docker:**
```bash
docker compose up -d
cd apps/api && uv run alembic upgrade head && cd ../..
```

**Option B — Zero-Docker SQLite (fastest way to explore):**
```bash
DATABASE_URL=sqlite+aiosqlite:///./hookpilot_dev.db \
  uv run --directory apps/api python scripts/init_db.py
```

### 4. Start the Backend & Frontend

In Terminal 1 (FastAPI on `http://localhost:8000`):
```bash
# If using Option A (PostgreSQL):
npm run dev:api

# If using Option B (SQLite):
DATABASE_URL=sqlite+aiosqlite:///./hookpilot_dev.db npm run dev:api
```

In Terminal 2 (Next.js Control Plane on `http://localhost:3000`):
```bash
npm run dev:web
```

Open **`http://localhost:3000`** in your browser.

---

## 7. How to Use HookPilot (Step-by-Step)

### A. Interactive Control Plane Walkthrough (`http://localhost:3000`)

1. **Verify Live Runtime:** Confirm the top header displays **`Healthy · DB connected`** and **`SSE Live`**.
2. **Run Chaos Simulation:** Click **Run Chaos Simulation**. HookPilot provisions the `chaos-demo` endpoint (if needed) and fires 5 scenarios through the real HMAC + idempotency + delivery pipeline:
   - `valid` → `202 Accepted` & delivered (`200`)
   - `duplicate` → sent twice with the same `X-Idempotency-Key` → deduplicated (`200`)
   - `bad_signature` → rejected (`401`)
   - `stale_timestamp` → rejected (`401`)
   - `schema_mutated` → accepted (`202`), triggers a **breaking Schema Drift alert** (`amount_cents`: `integer → string`, `unexpected_nested`: `added`)
3. **Inspect an Event:** Click any row in **Live Event Stream** to view its formatted JSON payload and ordered **Delivery Attempts** (`#1 succeeded · 200 · 4.5 ms`).
4. **Resolve Schema Drift (Human-in-the-Loop):** Switch to **Schema Drift (1 open)**, inspect the field-level diff table, and click **Acknowledge** or **Accept as Baseline**.
5. **Simulate Outage → Circuit Breaker → DLQ Replay:**
   - On the endpoint row under **Endpoint Health & Circuit Breakers**, click **Inject 500** (`sim://fail-500`).
   - Run simulations or send events to watch retries accumulate and events land in **Dead Letter Queue**.
   - Click **Set sim://ok**, open the **Dead Letter Queue** tab, and click **Replay All & Process** to recover every failed delivery in one click.

### B. Sending Real Signed Webhooks Programmatically

1. Create an endpoint (via the **New Endpoint** button in the UI or via API):
   ```bash
   curl -sS -X POST http://localhost:8000/api/v1/endpoints \
     -H "Content-Type: application/json" \
     -d '{
       "name": "Acme Billing",
       "slug": "acme-billing",
       "target_url": "sim://ok",
       "max_retries": 5,
       "circuit_failure_threshold": 5,
       "circuit_recovery_seconds": 60
     }'
   ```
   Copy the returned one-time `signing_secret` (`whsec_...`) for the producer. `outbound_secret` (`whout_...`) goes to the destination.

2. Sign and send a webhook (Python one-liner):
   ```bash
   SECRET="whsec_your_secret_here"
   python3 - <<'PY' "$SECRET"
   import hashlib, hmac, json, sys, time, urllib.request

   secret = sys.argv[1]
   ts = str(int(time.time()))
   body = json.dumps({"type": "invoice.paid", "amount_cents": 4900, "currency": "USD"}).encode()
   sig = "v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()

   req = urllib.request.Request(
       "http://localhost:8000/api/v1/ingest/acme-billing",
       data=body,
       method="POST",
       headers={
           "Content-Type": "application/json",
           "X-HookPilot-Timestamp": ts,
           "X-HookPilot-Signature": sig,
           "X-Idempotency-Key": "inv_2026_0001",
       },
   )
   with urllib.request.urlopen(req) as resp:
       print(resp.status, resp.read().decode())
   PY
   ```
   Re-run the exact same script — the second request returns **`200`** with `"deduplicated": true` and the identical `event_id`.

---

## 8. Using the Antigravity Plugin, MCP App & Multi-Agent Workflow

When you open this repository as a workspace in **Google Antigravity**, `.agents/plugins/hookpilot/` is discovered automatically:

1. **Open the HookPilot MCP App:**
   - Click the `+` menu in Antigravity's side pane (or left sidebar) and select **HookPilot**, or ask the agent: *"Open the HookPilot MCP App dashboard"*.
   - View OpenAPI contract status, harness inventory, live runtime SLA metrics, trigger chaos simulations, and acknowledge drift alerts directly inside Antigravity.
2. **Run the 4-Agent Parallel PR Review Workflow *(Antigravity-only)*:**
   - Ask Antigravity: *"Run `workflows/review_pr.py` with `base_ref="main"`"* (this workflow uses Antigravity's `run_workflow` runtime primitives and runs only in Antigravity).
   - The script passes the chunked unified diff plus file list to 4 specialist reviewers in parallel, independently verifies every `high`/`medium` finding (dropping unconfirmed ones), and prints a unified JSON merge verdict with confirmed vs. dropped counts.
3. **Evolving the API with Zero Drift:**
   - Edit any FastAPI route/schema in `apps/api/src/hookpilot/`.
   - Run `npm run contract:sync` to update `packages/api-client/openapi.json` and `packages/api-client/src/schema.d.ts`.
   - If you forget, the `contract_drift_stop.py` `Stop` hook blocks completion until the contract is synced.

---

## 9. API Reference

Interactive OpenAPI docs are available at `http://localhost:8000/docs` when FastAPI is running.

| Domain | Method & Path | Operation ID | Description |
| :--- | :--- | :--- | :--- |
| **System** | `GET /api/v1/health` | `getHealth` | Service version, environment, and DB connectivity probe |
| **Endpoints** | `POST /api/v1/endpoints` | `createEndpoint` | Register endpoint; returns raw `signing_secret` and `outbound_secret` once |
| | `GET /api/v1/endpoints` | `listEndpoints` | List endpoints with masked `secret_preview` |
| | `GET /api/v1/endpoints/{endpoint_id}` | `getEndpoint` | Get single endpoint metadata |
| | `PATCH /api/v1/endpoints/{endpoint_id}` | `updateEndpoint` | Update URL, active state, retries, or circuit thresholds |
| | `POST /api/v1/endpoints/{endpoint_id}/rotate-secret` | `rotateEndpointSecret` | Zero-downtime inbound secret rotation with grace period |
| | `POST /api/v1/endpoints/{endpoint_id}/rotate-outbound-secret` | `rotateEndpointOutboundSecret` | Zero-downtime outbound secret rotation with grace period |
| | `POST /api/v1/endpoints/{endpoint_id}/reset-circuit` | `resetEndpointCircuit` | Human-in-the-Loop circuit breaker reset |
| **Ingestion** | `POST /api/v1/ingest/{endpoint_slug}` | `ingestWebhook` | Constant-time HMAC + anti-replay + DB idempotent ingest |
| **Events** | `GET /api/v1/events` | `listEvents` | Filterable list of ingested events |
| | `GET /api/v1/events/{event_id}` | `getEvent` | Full event payload, redacted headers & attempt history |
| **Deliveries & DLQ** | `POST /api/v1/deliveries/process` | `processDeliveries` | Deterministically process due deliveries |
| | `GET /api/v1/dlq` | `listDeadLetterEvents` | List `dead_letter` events |
| | `POST /api/v1/dlq/{event_id}/replay` | `replayDeadLetterEvent` | Replay one DLQ event back to `pending` |
| | `POST /api/v1/dlq/replay` | `replayDeadLetterBatch` | Batch replay DLQ events with optional circuit reset |
| **Schema Drift** | `GET /api/v1/drift/alerts` | `listDriftAlerts` | List schema drift alerts (`open`/`acknowledged`/`baseline_updated`) |
| | `POST /api/v1/drift/alerts/{alert_id}/acknowledge` | `acknowledgeDriftAlert` | Acknowledge drift without updating baseline |
| | `POST /api/v1/drift/alerts/{alert_id}/accept-baseline` | `acceptDriftBaseline` | Promote mutated payload schema to new baseline |
| **Telemetry & SSE** | `GET /api/v1/telemetry/overview` | `getTelemetryOverview` | Global + per-endpoint SLA metrics and `p50`/`p95` latency |
| | `GET /api/v1/stream/events` | `streamEvents` | Live Server-Sent Events (`text/event-stream`) feed |
| **Simulator** | `POST /api/v1/simulator/run` | `runChaosSimulation` | Execute chaotic webhook scenarios end-to-end |

---

## 10. The 8-Gate Verification Pipeline

Run **`./scripts/verify.sh`** (or `npm run verify`) to verify the entire monorepo in ~10 seconds:

1. **API Lint:** `uv run ruff check src tests scripts`
2. **API Typecheck:** `uv run mypy src` (`strict = true`, 38 source files)
3. **API Test Suite:** `uv run pytest` on SQLite, then again on PostgreSQL when `TEST_DATABASE_URL` is set (20 tests covering HMAC, rotation grace windows, 10-way concurrent idempotency races, outbound wire-byte signing, header redaction, backoff bounds, circuit breaker state transitions, DLQ replay, schema drift, SLA telemetry, and `EventBus` cleanup)
4. **OpenAPI & TS Contract Zero-Drift Check:** `./scripts/check-contract.sh` (diffs live FastAPI OpenAPI against `openapi.json` and freshly generated `schema.d.ts`)
5. **Hooks & Workflow Self-Test:** Validates JSON allow/deny/clean outputs on `safety_guard.py` and `contract_drift_stop.py`, plus `PyCF_ALLOW_TOP_LEVEL_AWAIT` compilation of `workflows/review_pr.py`
6. **MCP Server & MCP App Verification:** `tsc --noEmit`, `esbuild` single-file HTML bundle, and live stdio JSON-RPC smoke test (`scripts/smoke-test.mjs`)
7. **Generated SDK Typecheck:** `npm --workspace @hookpilot/api-client run typecheck`
8. **Next.js Typecheck & Production Build:** `tsc --noEmit` + `next build`

---

## 11. Repository Structure & Documentation

```text
hookpilot/
├── apps/
│   ├── api/                 # FastAPI + Pydantic v2 + SQLAlchemy Async + Alembic + Pytest
│   └── web/                 # Next.js 15 App Router + TypeScript strict + Tailwind CSS v4
├── packages/
│   ├── api-client/          # Generated OpenAPI TypeScript SDK (openapi.json + schema.d.ts)
│   └── mcp-server/          # Antigravity MCP Server + single-file MCP App + stdio smoke test
├── .agents/
│   └── plugins/hookpilot/   # Installable Antigravity Plugin (rules, skills, agents, hooks, MCP)
├── workflows/
│   └── review_pr.py         # Parallel 4-angle multi-agent PR review workflow
├── docs/
│   ├── adrs/                # 0001-stack-and-openapi-contract.md, 0002-agentic-harness-architecture.md
│   ├── specs/               # Phase specs (0001–0003)
│   ├── HARNESS_EVOLUTION.md # Real agent/env failure post-mortems & permanent guards
│   └── INTERVIEW_DEMO.md    # 5-minute live interview demo script
├── scripts/
│   ├── check-contract.sh    # Zero-drift OpenAPI + TS schema verifier
│   └── verify.sh            # Unified 8-gate verification pipeline
└── docker-compose.yml       # Local PostgreSQL 16
```
