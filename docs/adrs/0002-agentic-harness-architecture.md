# ADR 0002: Antigravity Agentic Harness & Closed-Loop Verification

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

Shipping production-quality software with 100% agentic execution requires deterministic guardrails, clear boundaries between autonomous execution and human approval, and automated feedback loops rather than ad-hoc prompting.

## Decision

Package the HookPilot engineering harness as an Antigravity Plugin under `.agents/plugins/hookpilot/`:

1. **Rules (`rules/AGENTS.md`):** Always-on architectural boundaries, security invariants (constant-time HMAC, Postgres idempotency), and mandatory `./scripts/verify.sh` completion gate.
2. **Skills (`skills/`):** Progressive-disclosure runbooks (`fde-spec`, `api-contract`, `browser-qa`) loaded on demand.
3. **Agent Charters (`agents/`):** Specialized personas (`api-engineer`, `ui-engineer`, `qa-verifier`) for parallel or isolated subagent delegation.
4. **Lifecycle Hooks (`hooks.json`):**
   - `PreToolUse` (`safety-guard`): Blocks destructive shell/git/SQL commands before execution.
   - `Stop` (`contract-drift-guard`): Prevents an agent from finishing a turn while FastAPI OpenAPI drift exists.
5. **Evolution Log (`docs/HARNESS_EVOLUTION.md`):** Every recurring agent failure or environment trap must result in a documented post-mortem and a new deterministic guard.

## Consequences

- The repository serves both as a functional FDE/Product Engineering product and as a portable, auditable blueprint for agentic software delivery.
- Verification is standardized into a single entrypoint (`./scripts/verify.sh`) run by agents, CI, and developers alike.
