# HookPilot — 5-Minute Live Interview Demo Script (Product Engineer / FDE)

Use this script to present **HookPilot** as both a **production-grade customer integration product** and a **100% agentic engineering harness** in technical interviews.

---

## Pre-Demo Setup (30 seconds before the call)

```bash
# Option A: PostgreSQL via Docker
docker compose up -d
cd apps/api && uv run alembic upgrade head && cd ../..

# Option B: Zero-Docker local SQLite (instant demo anywhere)
DATABASE_URL=sqlite+aiosqlite:///./hookpilot_demo.db uv run --directory apps/api python scripts/init_db.py

# Start backend + frontend (two terminals)
npm run dev:api   # or prefix with DATABASE_URL=sqlite+aiosqlite:///./hookpilot_demo.db
npm run dev:web
```

Open `http://localhost:3000` in your browser and `/Users/brunoduarte/Developer/hookpilot` in Antigravity.

---

## Minute-by-Minute Walkthrough

### 0:00 – 1:00 · The Pitch & Architecture (Product + FDE Framing)
- **Say:** *"HookPilot is a Customer Integration & Webhook Control Plane built end-to-end with a 100% agentic workflow in Antigravity. Instead of 'vibe coding', I designed the repository as a deterministic harness — specs, ADRs, OpenAPI → TypeScript zero-drift codegen, lifecycle hooks, a custom MCP App side-pane, and closed-loop browser QA."*
- Briefly show the repo layout:
  - `apps/api/` (FastAPI, Pydantic v2, SQLAlchemy async, Alembic, Postgres)
  - `packages/api-client/` (generated OpenAPI → TS SDK)
  - `apps/web/` (Next.js App Router, strict TypeScript)
  - `.agents/plugins/hookpilot/` (Antigravity Plugin: `AGENTS.md`, Skills, Hooks, MCP App)
  - `workflows/review_pr.py` (4-agent parallel review workflow)

### 1:00 – 2:30 · Live Chaos Simulation, HMAC & Concurrency Idempotency
- On `http://localhost:3000`, point out **`Healthy · DB connected`** and **`SSE Live`**.
- Click **Run Chaos Simulation**:
  - Highlight the banner: `3 accepted / 1 deduplicated / 2 rejected (401)` — explaining constant-time HMAC (`hmac.compare_digest`), anti-replay timestamp tolerance (`±300s`), and database-enforced idempotency (`UNIQUE(endpoint_id, idempotency_key)` tested under a 10-way `asyncio.gather` concurrency race).
  - Click an event in **Live Event Stream** to open the **Event Inspector** showing JSON payload and delivery attempt latency (`4.5 ms`, HTTP `200`).

### 2:30 – 3:30 · Breaking Schema Drift + Human-in-the-Loop + DLQ Replay
- Switch to **Schema Drift (1 open)**:
  - Show the `breaking` diff detected automatically on `invoice.paid`: `amount_cents` (`integer → string`) and `unexpected_nested` (`added`).
  - Explain the **Autonomy vs. Human-in-the-Loop** boundary: HookPilot detects and classifies drift autonomously, while a human decides whether to **Acknowledge** or **Accept as Baseline**. Click **Accept as Baseline** and show open drift drop to `0`.
- Optional 30s bonus (if time allows): Click **Inject 500** on the endpoint row, run simulation to show retries + circuit breaker + DLQ, toggle back to **Set sim://ok**, and click **Replay All & Process** in the DLQ tab.

### 3:30 – 4:30 · The Antigravity Harness, Hooks & MCP App
- Show `.agents/plugins/hookpilot/hooks.json` and explain the two real lifecycle guards:
  1. `safety_guard.py` (`PreToolUse`): hard-denies destructive git/shell/SQL commands.
  2. `contract_drift_stop.py` (`Stop`): blocks an agent turn from ending if FastAPI OpenAPI drifted from `packages/api-client/openapi.json`.
- Open the **HookPilot** MCP App in the Antigravity side pane (`open_hookpilot_dashboard`), showing live contract status, harness inventory, runtime SLA metrics, and interactive chaos/drift actions inside Antigravity.

### 4:30 – 5:00 · Scientific Rigor (`HARNESS_EVOLUTION.md` + `verify.sh` + `review_pr.py`)
- Run `./scripts/verify.sh` (takes ~10s) showing all 8 gates passing (Ruff, Mypy strict, Pytest, OpenAPI/TS zero-drift diff, Hook self-tests, MCP Server build + stdio protocol smoke test, `@hookpilot/api-client` typecheck, and Next.js production build).
- Open `docs/HARNESS_EVOLUTION.md` and walk through 1 real post-mortem (e.g., Entry `#002`: SQLAlchemy async `MissingGreenlet` after rollback & compile-time OpenAPI catch) showing how every agent failure becomes a permanent deterministic guard.

---

## High-Signal Answers to Common Follow-Up Questions

- **"How do you prevent agents from introducing silent bugs across Python and TypeScript?"**
  FastAPI exports a deterministic OpenAPI JSON schema, `openapi-typescript` generates `schema.d.ts`, `apps/web` is forbidden by `AGENTS.md` from hand-writing backend DTOs, `contract_drift_stop.py` catches drift on `Stop`, and `./scripts/verify.sh` diffs both files before compiling Next.js.
- **"Why did you build a custom MCP App and workflow instead of just using prompts?"**
  An FDE turns one-off solutions into repeatable platforms. Packaging Rules, Skills, Hooks, and an interactive MCP App as a versioned plugin makes the exact same guardrails portable across any teammate or customer repo.
- **"How do you validate UX quality without manually clicking every screen after every PR?"**
  Closed-loop Browser Subagent QA (`skills/browser-qa/SKILL.md`): agents boot the stack, click through real user workflows, assert zero console/network errors, verify drift diffs and baseline actions visually, and attach screenshot evidence.
