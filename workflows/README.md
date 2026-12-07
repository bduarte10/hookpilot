# HookPilot Multi-Agent Workflows

Dynamic Python workflows executed via Antigravity's `run_workflow` tool.

## `review_pr.py`

Fans out 4 read-only specialist review agents in parallel across the current diff (or latest commit `HEAD` on a clean branch):

1. **Architecture & Harness Boundaries** — verifies ADRs, `AGENTS.md`, and zero hand-written frontend DTOs.
2. **Security, HMAC & Idempotency** — audits constant-time HMAC, anti-replay, secret masking, Postgres idempotency, and async SQLAlchemy session safety.
3. **OpenAPI Contract & Type Safety** — checks `response_model`, `operation_id`, and OpenAPI/TypeScript sync.
4. **Product UX, SSE & QA Coverage** — audits semantic HTML/a11y, EventSource/EventBus cleanup, and Human-in-the-Loop flows.

Example invocation from Antigravity:
```text
Run the workflow at workflows/review_pr.py with base_ref="main"
```
