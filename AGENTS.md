# HookPilot Agentic Engineering Rules

These rules apply to every agent and person working in this repository. This file is the single source: the Antigravity plugin (`.agents/plugins/hookpilot/rules/AGENTS.md`) is a symlink to it and `CLAUDE.md` imports it.

## 0. Task Flow

- Work starts from a GitHub issue that states the problem, the invariants, any decision reserved for a human, and a runnable definition of done. See `CONTRIBUTING.md`.
- If the issue is labeled `needs-decision`, stop and ask; do not pick an option yourself.
- One issue per branch and per pull request; the PR body links the issue (`Closes #N`).
- Never merge. A human merges after CI passes.

## Runbooks

Read the matching runbook before starting; they are plain Markdown and do not depend on any agent tool:

- `.agents/plugins/hookpilot/skills/fde-spec/SKILL.md`: writing a spec in `docs/specs/`.
- `.agents/plugins/hookpilot/skills/api-contract/SKILL.md`: changing FastAPI routes or Pydantic schemas.
- `.agents/plugins/hookpilot/skills/browser-qa/SKILL.md`: verifying UI changes against the running stack.

## 1. Architecture & Contract Boundaries

- `apps/api/` (FastAPI + Pydantic v2 + SQLAlchemy Async + Alembic) owns all domain logic, database models, and API schemas.
- `packages/api-client/` (`openapi.json` and `src/schema.d.ts`) is **generated output only**. Never hand-edit generated schema files.
- `apps/web/` (Next.js App Router + TypeScript strict) must consume backend types exclusively through `@hookpilot/api-client`. Never duplicate backend DTOs or hand-write API response interfaces in the frontend.
- Whenever FastAPI routes, request models, or response models change, run `npm run contract:sync` immediately.

## 2. Spec-First & Decision Discipline

- Before implementing any new phase or major capability, write a spec in `docs/specs/` defining data contracts, invariants, autonomy vs. human-in-the-loop boundaries, and deterministic verification oracles.
- Record significant architectural choices as numbered ADRs in `docs/adrs/`.

## 3. Backend Security & Reliability Invariants

- Always verify webhook HMAC signatures using constant-time comparison (`hmac.compare_digest`) and enforce anti-replay timestamp tolerance.
- Enforce idempotency at the PostgreSQL layer (unique constraints / atomic upserts), never solely via in-memory checks.
- Use async SQLAlchemy sessions (`AsyncSession`), explicit transaction boundaries, and Pydantic v2 models with clean `operation_id` names on routes.
- Never silently swallow errors on delivery or ingestion paths; return structured error responses and log actionable context without leaking secrets.

## 4. Mandatory Verification Gate

- Do not claim any task is complete until `./scripts/verify.sh` passes end-to-end (Ruff, Mypy strict, Pytest, OpenAPI/TS contract drift check, Hook self-tests, `@hookpilot/api-client` typecheck, and `@hookpilot/web` typecheck + production build).
- The `api-postgres` CI job is also part of the gate and must be green before a task is done. `verify.sh` runs the PostgreSQL tests only when `TEST_DATABASE_URL` is set (see `CONTRIBUTING.md`); without it, row-locking regressions are caught only by that job.

## 5. Harness Evolution Discipline

- Whenever an agent hits a recurring mistake, environment trap, or escaped bug, document it in `docs/HARNESS_EVOLUTION.md` and encode a permanent guard (Rule, Skill, Hook, or deterministic test) so that failure mode cannot repeat.
