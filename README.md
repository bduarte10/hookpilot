# HookPilot

**Customer Integration & Webhook Control Plane** built end-to-end with a **100% agentic workflow** in Google Antigravity — pairing a full-stack Product/FDE application (`Next.js` + `FastAPI` + `PostgreSQL`) with an installable **Antigravity Plugin** (`Rules`, `Skills`, `Agents`, `Hooks`, **MCP Server + MCP App**), a **dynamic multi-agent review workflow** (`workflows/review_pr.py`), and a unified **8-gate verification pipeline**.

> **Presenting in an interview?** See the 5-minute live walkthrough in [`docs/INTERVIEW_DEMO.md`](docs/INTERVIEW_DEMO.md).

---

## Architecture

```text
hookpilot/
├── apps/
│   ├── api/                 # FastAPI (Python 3.13) + Pydantic v2 + SQLAlchemy Async + Alembic
│   └── web/                 # Next.js 15 App Router (TypeScript strict + Tailwind CSS v4)
├── packages/
│   ├── api-client/          # Generated OpenAPI TypeScript SDK (openapi-fetch + openapi-typescript)
│   └── mcp-server/          # Antigravity MCP Server + single-file MCP App (TS + esbuild)
├── .agents/
│   └── plugins/hookpilot/   # Antigravity Plugin: rules, skills, subagents, hooks & mcp_config.json
├── workflows/
│   └── review_pr.py         # Parallel 4-angle multi-agent PR review via `run_workflow`
├── docs/
│   ├── adrs/                # Architecture Decision Records
│   ├── specs/               # Phase specifications (0001–0003)
│   ├── HARNESS_EVOLUTION.md # Real agent/env post-mortems & permanent harness upgrades
│   └── INTERVIEW_DEMO.md    # 5-minute live demo script for Product Eng / FDE interviews
├── scripts/
│   ├── check-contract.sh    # Zero-drift OpenAPI + TypeScript schema verifier
│   └── verify.sh            # Unified 8-gate verification pipeline
└── docker-compose.yml       # Local PostgreSQL 16
```

## Capabilities

### Product & FDE Core (`apps/api` + `apps/web`)
- **HMAC & Anti-Replay Security:** Constant-time `v1=` HMAC-SHA256 verification (`hmac.compare_digest`), configurable `±300s` replay window, masked secret previews on reads, and zero-downtime secret rotation with grace periods.
- **Database-Enforced Idempotency:** `UNIQUE(endpoint_id, idempotency_key)` constraint tested under 10-way concurrent `asyncio.gather` races (`202 Accepted` on first ingest, `200 OK` `deduplicated=true` on duplicates).
- **Resilient Delivery Engine & DLQ:** Exponential backoff with jitter, per-endpoint circuit breakers (`closed → open → half_open → closed`), built-in `sim://` chaos targets, and Human-in-the-Loop single/batch DLQ replay.
- **Automatic Schema Drift Detector:** Recursive JSON Schema inference and structural payload diffing (`breaking`: `type_changed`/`removed`; `additive`: `added`) with Human-in-the-Loop **Acknowledge** and **Accept as Baseline** flows.
- **Real-Time Control Plane UI:** Live SSE stream (`/api/v1/stream/events`), SLA dashboard (`success_rate_pct`, `p50`/`p95` latency, circuit controls), Event Inspector, Schema Drift diff view, DLQ panel, and one-click **Run Chaos Simulation**.

### Agentic Engineering Harness (`.agents/plugins/hookpilot` + `packages/mcp-server` + `workflows/`)
- **Zero-Drift OpenAPI Contract Gate:** FastAPI exports deterministic JSON → `openapi-typescript` generates `schema.d.ts` → `contract_drift_stop.py` (`Stop` hook) prevents finishing a turn with contract drift.
- **Safety Guard Hook:** `safety_guard.py` (`PreToolUse`) hard-denies destructive shell/git/SQL commands.
- **Antigravity MCP App (`open_hookpilot_dashboard`):** Opens in the side pane (`aux_pane`) or sidebar (`global`) to inspect contract status, harness inventory, and live telemetry, run chaos simulations, and acknowledge drift alerts directly inside Antigravity.
- **Parallel Multi-Agent Review Workflow:** `workflows/review_pr.py` fans out 4 specialist reviewers concurrently (Architecture, Security/HMAC, OpenAPI Contract, Product UX/QA) and outputs a structured merge verdict.

---

## Quickstart

1. **Install dependencies:**
   ```bash
   uv sync --directory apps/api
   npm install
   ```

2. **Build the MCP Server/App, sync the OpenAPI contract, and run all 8 verification gates:**
   ```bash
   npm run contract:sync
   ./scripts/verify.sh
   ```

3. **Start the database (PostgreSQL via Docker OR instant local SQLite):**
   ```bash
   # Option A — PostgreSQL 16
   docker compose up -d
   cd apps/api && uv run alembic upgrade head && cd ../..

   # Option B — Zero-Docker SQLite for local demos
   DATABASE_URL=sqlite+aiosqlite:///./hookpilot_dev.db uv run --directory apps/api python scripts/init_db.py
   ```

4. **Start the development servers:**
   ```bash
   npm run dev:api   # FastAPI on http://localhost:8000
   npm run dev:web   # Next.js on http://localhost:3000
   ```
