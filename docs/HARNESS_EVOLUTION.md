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

---

## Entry #004 — Multi-Agent Review Workflow Catches Outbound HMAC Canonicalization Bug & MCP DTO Duplication

- **Date:** 2026-12-06
- **Phase:** Fase 3 (Live `workflows/review_pr.py` Verification)
- **Trigger / Observation:**
  Running our 4-angle parallel review workflow (`workflows/review_pr.py`) immediately returned `[BLOCK]` on Security & `[WARN]` on Architecture/Contracts with three high-signal real findings:
  1. **Outbound HMAC Wire Mismatch (`services/delivery.py`):** `_build_outbound_headers` signed canonical sorted JSON bytes (`json.dumps(..., sort_keys=True)`), while `httpx` transmitted unsorted `json=payload` bytes — which would break HMAC verification on real downstream HTTP receivers.
  2. **Header Length & Redaction (`routes/ingest.py`):** Oversized `X-Idempotency-Key` / `event_type` headers could trigger PostgreSQL `DataError` instead of HTTP `400`, and sensitive inbound auth headers (`Authorization`, `Cookie`, `X-Api-Key`) were persisted unredacted.
  3. **DTO Duplication (`packages/mcp-server`):** The MCP Server initially hand-wrote backend response types instead of importing `@hookpilot/api-client`, weakening compile-time drift detection.
- **Root Cause:** Outbound delivery separated JSON serialization from HTTP transmission, and the new MCP workspace skipped `@hookpilot/api-client` reuse.
- **Harness Upgrade Applied:**
  - Refactored `DeliveryTransport.send()` to transmit the exact canonical `raw_body: bytes` signed by `_build_outbound_request()`, and added regression test `test_outbound_delivery_signs_exact_wire_bytes`.
  - Added header length validation (`400` on `>255`/`>120`) and automatic `[REDACTED]` masking of sensitive inbound headers with regression tests in `test_hmac_and_ingest.py`.
  - Refactored `@hookpilot/mcp-server` to consume `createApiClient` and generated types from `@hookpilot/api-client`, plus `zod` runtime validation in the MCP App client.
- **Verification:** Re-ran `./scripts/verify.sh` (all 8 gates passing, 20/20 pytest including outbound wire HMAC + header redaction regression tests, zero-drift OpenAPI/TS across both `apps/web` and `packages/mcp-server`).

---

## Entry #005 — The Harness Only Existed for One Agent

- **Date:** 2026-12-07
- **Phase:** Post-Fase 3 (code review, issues #1–#9)
- **Trigger / Observation:**
  1. A code review session ran in Claude Code. None of the rules, hooks or runbooks loaded: they lived only in `.agents/plugins/hookpilot/`, a layout read by Antigravity alone. The agent could have run `git reset --hard` or ended a turn with OpenAPI drift and nothing would have stopped it.
  2. The `verify.sh` gate ran only on the author's machine. No check ran on GitHub, so the repository showed no evidence that the gates pass.
  3. There was no written way to hand work to an agent: no issue form, no PR template, no rule for when a spec comes first.
- **Root Cause:** The harness was designed around one tool's plugin format instead of the repository. Only `verify.sh` was tool-agnostic, and nothing ran it outside a local shell.
- **Harness Upgrade Applied:**
  - CI runs `./scripts/verify.sh` on every push to `main` and every PR (#10).
  - `AGENTS.md` moved to the repository root as the single source of rules; the Antigravity plugin path is a symlink to it and `CLAUDE.md` imports it.
  - `safety_guard.py` and `contract_drift_stop.py` accept the Claude Code hook payload (`--claude-code`), wired in `.claude/settings.json`. In that mode the safety guard emits nothing for allowed commands, because an explicit `allow` would bypass the user's permission prompt.
  - Task flow documented in `CONTRIBUTING.md`, with an *Agent task* issue form and a PR template (#11).
- **Verification:** `verify.sh` gate 5 now self-tests both hook payload formats; a headless Claude Code session started in the repository root blocked `git push --force` through the hook and ran `git status` normally. Project hooks load from the directory where the session starts, so a session opened in a parent folder does not get them.

---

## Entry #006 — The Mandatory Gate Skipped the Row-Locking Test

- **Date:** 2026-12-07
- **Phase:** Post-Fase 3 (issue #14, found while working on #6)
- **Trigger / Observation:** `verify.sh` ran pytest on SQLite only, so `test_concurrent_workers_never_deliver_an_event_twice` was skipped. Removing `with_for_update(skip_locked=True)` from `services/delivery.py` left the gate green; only the `api-postgres` CI job failed.
- **Root Cause:** The PostgreSQL tests were added as a CI job without updating the gate that `AGENTS.md` tells agents to run.
- **Harness Upgrade Applied:**
  - `verify.sh` gate 3 runs pytest on SQLite, then on PostgreSQL when `TEST_DATABASE_URL` is set, and prints that the stage was skipped otherwise.
  - `AGENTS.md` §4 and `CONTRIBUTING.md` make the `api-postgres` CI job part of the gate.
- **Verification:** With a migrated `postgres:16`, `verify.sh` fails when `SKIP LOCKED` is removed and passes when it is restored.

---

## Entry #007 — Parallel Agents Collided on a Temp File

- **Date:** 2026-12-07
- **Phase:** Post-Fase 3 (issue #19, found while working on #14 and #15 in parallel)
- **Trigger / Observation:** Two `./scripts/verify.sh` runs in two worktrees failed at gate 4 with `mktemp: mkstemp failed on /tmp/hookpilot-schema.XXXXXX.d.ts: File exists`. A rerun passed. BSD `mktemp` (macOS) randomizes only trailing `X`s, so a template with `.d.ts` after them creates a fixed path.
- **Root Cause:** `scripts/check-contract.sh` used a `mktemp` template with a suffix after the `X`s. The bug is invisible on Linux GNU `mktemp`, which accepts the same template.
- **Harness Upgrade Applied:**
  - `scripts/check-contract.sh` now uses a template that ends in `X`s and fails fast if any `scripts/*.sh` template has characters after its `X`s.
- **Verification:** Two concurrent `./scripts/check-contract.sh` runs on macOS both pass with zero drift.

---

## Entry #008 — The Drift Hook Reported "No Drift" When It Could Not Check

- **Date:** 2026-12-07
- **Phase:** Post-Fase 3 (issue #8)
- **Trigger / Observation:** `contract_drift_stop.py` returned `{}` (clean) when neither `apps/api/.venv` nor `uv` existed, and when the export failed with output lacking the word `OpenAPI`. It compared only `openapi.json`, so a stale `schema.d.ts` passed the hook.
- **Root Cause:** The hook re-implemented part of `check-contract.sh` and treated every unexpected outcome as success.
- **Harness Upgrade Applied:**
  - The hook runs `scripts/check-contract.sh` (both artifacts). Any failure to run it, including a missing `uv`, returns a `continue` or `block` decision with the error.
  - `verify.sh` gate 5 builds a fixture repo and checks: drift in `openapi.json`, drift only in `schema.d.ts`, and a missing `uv`.
- **Verification:** `./scripts/verify.sh` passes on the clean tree; the fixture cases assert the block decision and its reason.

---

## Entry #009 — Diff-Aware Review Workflow, Independent Verification & Historical Replays (#9)

- **Date:** 2026-12-10
- **Phase:** Harness hardening (issue #9)
- **Trigger / Observation:**
  The original `workflows/review_pr.py` gave specialist reviewers only up to 40 changed file names (no unified diff), hardcoded the `flash` model, and emitted unverified findings straight into the merge verdict.
- **Harness Upgrade Applied:**
  - Updated `workflows/review_pr.py` (Antigravity-only) to pass the **unified diff** (chunked per file without splitting files, omitting noisy lockfiles/generated outputs from inline chunks) plus the full changed file list.
  - Switched reviewer/verifier defaults from hardcoded `flash` to `inherit` (configurable via `Args`).
  - Added an **Independent Verification** phase that re-checks every `high` and `medium` finding against the target git ref, drops unconfirmed findings, recomputes verdicts strictly from confirmed findings, and reports `verification_summary` (`checked_high_medium`, `confirmed`, `dropped`).
  - Fixed two workflow issues discovered during live replay: (1) merging chunk findings by canonical angle name from `ANGLES` rather than model-echoed strings, and (2) batching verification **per file** in bounded slices of 4 files (`pipeline` + `parallel`) to prevent HTTP 429 burst exhaustion on large multi-file PRs.
  - Documented in `README.md` and `workflows/README.md` that `workflows/review_pr.py` runs only in Antigravity.
- **Replay Results:**
  1. **`d777ae5` (the commit immediately before `f9d1b73`, 20 files, 2 diff chunks):**
     - **Result:** `checked=12, confirmed=12, dropped=0`, `overall_verdict=warn`.
     - **Caught:** MCP Server hand-written backend DTOs & raw `fetch` violating ADR 0001, fail-open contract health reporting (`inspectContract`), error collapsing in `fetchJsonWithTimeout`, missing runtime validation / unsafe casts in `client.ts`, `smoke-test.mjs` offline-only coverage, and `review_pr.py`'s own silent 40-file truncation and ignored `git` exit codes.
     - **Missed:** The outbound HMAC canonicalization bug in `apps/api/src/hookpilot/services/delivery.py` was **not** caught on `d777ae5~1..d777ae5` because `d777ae5` did not modify `delivery.py` (the bug was introduced earlier in `e0bb7b0`). A diff-scoped reviewer only inspects files changed in the reviewed range.
  2. **`e0bb7b0` (the Phase 1 commit that introduced `delivery.py` and the outbound HMAC bug, 37 files, 3 diff chunks):**
     - **Result:** Phase 2 completed all 12 specialist reviewer runs (3 chunks × 4 angles) and surfaced 48 `high`/`medium` candidate findings across `delivery.py`, `ingest.py`, `endpoints.py`, `worker.py`, `hmac_auth.py`, `simulator.py`, and `openapi.json`; Phase 3 hit HTTP `429 ResourceExhausted` when fanning out 48 individual verifier agents in one burst.
     - **Action taken:** Replaced 1-agent-per-finding verification with per-file batched verification (`VERIFY_BATCH_SCHEMA`) in bounded concurrency slices (`verify_concurrency=4`) so large commits verify in ~8–12 calls instead of 48.
  3. **`72091cd` (README expansion commit, 2 files, 1 diff chunk):**
     - **Result:** `checked=1, confirmed=1, dropped=0` (+ 1 low), `overall_verdict=warn`.
     - **Caught:** Cross-checking README claims against ref `72091cd` caught **issue #3** (unauthenticated management APIs + missing SSRF validation on `target_url`), **issue #2** (shared inbound/outbound `signing_secret`), and CLI secret exposure via `sys.argv[1]` in the README signing example.
     - **Missed:** Runtime bugs in untouched files not referenced in `72091cd`'s diff (`#1` anti-replay bypass with a new `X-Idempotency-Key`, `#4` delivery batch row locks across HTTP I/O, `#5` worker exception swallowing, `#7` `safety_guard` denylist gaps).
- **Verification:** `./scripts/verify.sh` passes (including `PyCF_ALLOW_TOP_LEVEL_AWAIT` compilation of `workflows/review_pr.py`), and historical replays on `d777ae5` and `72091cd` completed end-to-end with verified evidence attached to every confirmed finding.

