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
