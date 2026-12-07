# Harness Evolution Log

This log documents real agent/environment failure modes encountered while building HookPilot and the deterministic harness upgrades introduced so each failure class cannot recur.

---

## Entry #001 — Toolchain Pinning, Offline Workspace Safety, and OpenAPI Stop Guard

- **Date:** 2026-12-06
- **Phase:** Fase 0 (Bootstrap)
- **Trigger / Observation:**
  1. The host machine had Python `3.14.4` as default alongside `3.13.13`, creating a risk of source-compiling native async/database dependencies when running `uv sync` on bleeding-edge Python.
  2. `pnpm` was shimmed via `corepack` and attempted an online registry fetch on every invocation, failing inside offline/sandboxed shells.
  3. Multi-language monorepos risk silent drift between FastAPI schemas and Next.js TypeScript clients when an agent updates a backend route and forgets to regenerate types.
- **Root Cause:** Implicit runtime defaults and non-enforced cross-language codegen steps.
- **Harness Upgrade Applied:**
  - Pinned `apps/api/.python-version` to `3.13` and `requires-python = ">=3.13,<3.14"` in `pyproject.toml`.
  - Standardized JS/TS monorepo tooling on `npm` workspaces instead of `corepack pnpm`.
  - Added `apps/api/scripts/export_openapi.py --check`, `./scripts/check-contract.sh`, and the `.agents/plugins/hookpilot/hooks/contract_drift_stop.py` `Stop` hook so any agent turn ending with OpenAPI drift is automatically flagged to run `npm run contract:sync`.
- **Verification:** `./scripts/verify.sh` validates Ruff, Mypy strict, Pytest, OpenAPI/TS diff checks, hook JSON behavior, and Next.js production build in one command.

---

## Entry #002 — Async Session Expiration After Rollback, OpenAPI Strict Input Types, and Sandboxed Live Browser QA

- **Date:** 2026-12-06
- **Phase:** Fase 1 → Fase 2
- **Trigger / Observation:**
  1. During Fase 1 idempotency testing, `session.commit()` / `session.rollback()` expired attached SQLAlchemy ORM instances (`Endpoint`, `WebhookEvent`), so reading `endpoint.id` on a subsequent query triggered a lazy load inside async SQLAlchemy (`MissingGreenlet`).
  2. During Fase 2 UI integration, `tsc --noEmit` immediately caught a contract mismatch where `openapi-typescript` typed Pydantic fields with defaults (`max_retries`, `circuit_failure_threshold`, `circuit_recovery_seconds`) as required properties on `EndpointCreate`.
  3. Docker daemon access is restricted inside sandboxed shells, which could otherwise block live E2E browser verification.
- **Root Cause:** Passing live ORM entities across commit/rollback boundaries instead of scalar IDs, and relying on external Docker containers for local UI smoke tests.
- **Harness Upgrade Applied:**
  - Refactored `ingest_webhook_event` to accept scalar `endpoint_id: uuid.UUID` and captured scalar attributes before `commit()`/`rollback()` in `ingest.py` and `simulator.py`.
  - Validated that the zero-drift `@hookpilot/api-client` + `tsc --noEmit` gate catches frontend/backend payload mismatches at compile time before runtime.
  - Added `apps/api/scripts/init_db.py` + portable SQLAlchemy column types (`Uuid`, `JSON().with_variant(JSONB(), "postgresql")`) so the live FastAPI + Next.js stack boots cleanly against SQLite for closed-loop Browser Subagent QA inside the sandbox, while production and Alembic migrations target PostgreSQL 16.
- **Verification:** `./scripts/verify.sh` (19/19 pytest, mypy strict across 38 files, zero-drift OpenAPI/TS, `next build`) + full live Browser Subagent E2E QA (0 console errors, 0 failed network requests).

---

## Entry #003 — Single-File MCP App CSP Packaging & Automated Stdio Protocol Verification

- **Date:** 2026-12-06
- **Phase:** Fase 3 (MCP App, Workflows & Portfolio Layer)
- **Trigger / Observation:**
  1. Antigravity renders MCP Apps inside isolated iframes with a strict `default-src 'none'` CSP — any external script or stylesheet fails silently with a blank frame.
  2. MCP servers often silently break tool `_meta`, `ui://` resource MIME types (`text/html;profile=mcp-app`), or `structuredContent` schemas when refactored unless verified over the real stdio transport.
- **Root Cause:** Shipping unbundled web assets or testing MCP tools only via unit imports instead of the actual JSON-RPC stdio wire protocol.
- **Harness Upgrade Applied:**
  - Bundled the `@modelcontextprotocol/ext-apps` UI client into a single self-contained HTML artifact (`packages/mcp-server/dist/control-plane.html`) via `esbuild`, using host CSS theme tokens with safe fallbacks and zero external asset loads.
  - Added an automated MCP stdio smoke test (`packages/mcp-server/scripts/smoke-test.mjs`) using `@modelcontextprotocol/sdk`'s `Client` + `StdioClientTransport` that exercises `listTools`, `listResources`, `readResource` (asserting MIME `text/html;profile=mcp-app`), and `callTool("open_hookpilot_dashboard")`, wired directly into `./scripts/verify.sh`.
- **Verification:** `./scripts/verify.sh` runs all 8 gates (API lint/types/tests, OpenAPI zero-drift check, hook self-tests, MCP server build + typecheck + stdio smoke test, API client typecheck, and Next.js production build) end-to-end.


