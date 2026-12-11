# HookPilot Multi-Agent Workflows (Antigravity-Only)

Dynamic Python workflows executed via Google Antigravity's `run_workflow` tool.
These workflows rely on Antigravity's runtime primitives (`phase`, `agent`, `parallel`, `log`) and **run only in Antigravity**.

## `review_pr.py`

Fans out 4 read-only specialist review agents in parallel with the **unified diff** (chunked per file when large) plus the full changed file list, then runs an **independent verification phase** that re-checks every `high` and `medium` finding and drops unconfirmed ones:

1. **Architecture & Harness Boundaries** — verifies ADRs, `AGENTS.md`, fail-closed hooks, and zero hand-written DTOs.
2. **Security, HMAC & Idempotency** — audits inbound/outbound HMAC, anti-replay, SSRF/auth, header redaction, Postgres idempotency, and DB lock scope.
3. **OpenAPI Contract & Type Safety** — checks `response_model`, `operation_id`, and OpenAPI/TypeScript sync.
4. **Product UX, SSE & QA Coverage** — audits semantic HTML/a11y, EventSource/EventBus cleanup, and Human-in-the-Loop flows.

### Examples

Review current branch against `main`:
```text
Run workflows/review_pr.py with base_ref="main"
```

Replay against a historical commit or commit range:
```text
Run workflows/review_pr.py with base_ref="c9ea7e0", head_ref="d777ae5"
Run workflows/review_pr.py with target_commit="72091cd"
```
