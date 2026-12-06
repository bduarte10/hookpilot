# HookPilot

**Customer Integration & Webhook Control Plane** built with a **100% agentic workflow** in Google Antigravity — pairing a full-stack product (`Next.js` + `FastAPI` + `PostgreSQL`) with an installable Antigravity engineering harness (`Rules`, `Skills`, `Agents`, `Hooks`, ADRs, and verification gates).

## Architecture

```text
hookpilot/
├── apps/
│   ├── api/                 # FastAPI (Python 3.13) + Pydantic v2 + SQLAlchemy Async + Alembic
│   └── web/                 # Next.js App Router (TypeScript strict + Tailwind CSS v4)
├── packages/
│   └── api-client/          # Generated OpenAPI TypeScript SDK (openapi-fetch + openapi-typescript)
├── .agents/
│   └── plugins/hookpilot/   # Antigravity Plugin: rules, skills, subagent charters & lifecycle hooks
├── docs/
│   ├── adrs/                # Architecture Decision Records
│   ├── specs/               # Phase specifications
│   └── HARNESS_EVOLUTION.md # Agent failure post-mortems & harness upgrades
├── scripts/
│   ├── check-contract.sh    # Zero-drift OpenAPI + TypeScript schema verifier
│   └── verify.sh            # Unified verification gate (lint, types, tests, contract, build)
└── docker-compose.yml       # Local PostgreSQL 16
```

## Quickstart

1. **Start PostgreSQL:**
   ```bash
   docker compose up -d
   ```

2. **Install dependencies:**
   ```bash
   cd apps/api && uv sync && cd ../..
   npm install
   ```

3. **Sync the OpenAPI TypeScript contract & run the full verification gate:**
   ```bash
   npm run contract:sync
   ./scripts/verify.sh
   ```

4. **Run the development servers:**
   ```bash
   npm run dev:api   # FastAPI on http://localhost:8000
   npm run dev:web   # Next.js on http://localhost:3000
   ```

## Roadmap

- **Fase 0 — Foundation & Agentic Harness (Current):** Monorepo, PostgreSQL, OpenAPI → TypeScript zero-drift pipeline, Antigravity plugin (`Rules`, `Skills`, `Hooks`), ADRs, and unified `./scripts/verify.sh`.
- **Fase 1 — FDE Backend Core:** Client & endpoint registry, HMAC signature verification with anti-replay, PostgreSQL-backed idempotency, async delivery worker with exponential backoff + jitter, circuit breaker, Dead Letter Queue (DLQ) with replay, and chaotic client simulator.
- **Fase 2 — Schema Drift, Live Stream & Control Plane UI:** Python JSON Schema drift detection, SSE live event stream, payload/schema diff inspector, SLA dashboard, one-click DLQ replay, and closed-loop Browser + Chrome DevTools QA.
- **Fase 3 — MCP App, Multi-Agent Workflows & Portfolio Layer:** Interactive Antigravity MCP App side-pane, `run_workflow` parallel review pipeline, harness metrics, and 5-minute live demo script.
