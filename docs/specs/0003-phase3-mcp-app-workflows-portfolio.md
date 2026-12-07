# Spec 0003: Fase 3 — Antigravity MCP Server + MCP App, Multi-Agent Workflows & Interview Portfolio Layer

- **Status:** Accepted
- **Date:** 2026-12-06
- **Owner:** HookPilot Platform & Harness

---

## 1. Problem & User Workflow

To position HookPilot as a flagship **Product Engineer / Forward Deployed Engineer (FDE)** agentic portfolio, the engineering harness itself should be inspectable and operable directly inside Antigravity without leaving the conversation or side pane, and code review should scale via scripted multi-agent orchestration.

**End-to-End Workflow:**
1. User opens HookPilot in Antigravity; the local plugin `.agents/plugins/hookpilot/` loads Rules, Skills, Hooks, and the `hookpilot` MCP Server.
2. User launches the **HookPilot** MCP App from chat (`open_hookpilot_dashboard`), the side pane `+` menu (`aux_pane`), or the left sidebar (`global`).
3. The self-contained MCP App renders:
   - OpenAPI → TypeScript contract status & route count.
   - Harness inventory (Rules, Skills, Hooks, ADRs, Specs).
   - Live Control Plane telemetry (Success Rate, p50/p95 latency, open Schema Drift alerts, DLQ count) fetched server-side from local FastAPI (`HOOKPILOT_API_URL`, default `http://localhost:8000`) with graceful offline fallback.
   - Interactive controls: **Refresh Snapshot**, **Run Chaos Simulation**, **Acknowledge Drift Alert**, and **Send Summary to Chat** (capability-gated on `message`).
4. Engineers run `workflows/review_pr.py` via Antigravity's `run_workflow` tool to fan out 4 specialist review agents in parallel (Architecture, Security/HMAC, OpenAPI Contract, Product UX/QA) and synthesize a structured merge verdict.

---

## 2. MCP Server & App Contracts

- **Resource:** `ui://hookpilot/control-plane.html` (`mimeType: "text/html;profile=mcp-app"`, `_meta: { ui: { prefersBorder: false } }`), bundled into a single self-contained HTML file via `esbuild` (zero external script/CSS dependencies under strict default CSP).
- **Tools:**
  - `open_hookpilot_dashboard` (entrypoint `aux_pane` + `global`, accepts `{}`): returns `content` text summary + `structuredContent` dashboard snapshot.
  - `get_harness_snapshot` (`visibility: ["app", "model"]`): refreshes the full harness + runtime telemetry snapshot.
  - `run_chaos_from_app` (`visibility: ["app"]`): app-only tool invoking `POST /api/v1/simulator/run` and returning the updated snapshot.
  - `acknowledge_drift_from_app` (`visibility: ["app"]`): app-only tool invoking `POST /api/v1/drift/alerts/{alert_id}/acknowledge` and returning the updated snapshot.

---

## 3. Deterministic Verification Oracles

- `npm --workspace @hookpilot/mcp-server run build` produces `dist/server.js` and self-contained `dist/control-plane.html` (< 10 MiB).
- `npm --workspace @hookpilot/mcp-server run typecheck` passes with strict TypeScript.
- Automated stdio MCP protocol smoke test (`packages/mcp-server/scripts/smoke-test.mjs`) verifies `initialize`, `tools/list`, `resources/list`, `resources/read` (`text/html;profile=mcp-app`), and `tools/call` (`open_hookpilot_dashboard`).
- `workflows/review_pr.py` passes Python syntax/lint validation (`ruff`) and uses exact Antigravity `run_workflow` primitives.
- `./scripts/verify.sh` integrates MCP build, typecheck, and stdio smoke test into the single verification gate.
