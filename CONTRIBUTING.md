# Contributing

Most changes here are written by coding agents and reviewed by a human. The flow below is the same for both.

## Flow

1. **Issue.** Open one with the *Agent task* form. It states the problem, the invariant, any decision reserved for a human, the issues it depends on, and runnable "done when" checks.
2. **Decision.** If the issue has the `needs-decision` label, the human picks an option and replaces the options in the issue body with "Decided:" and the choice. The agent does not start before that, nor before every issue under *Depends on* is merged.
3. **Spec (only when required).** A PR that adds `docs/specs/NNNN-*.md` and nothing else, using the `fde-spec` runbook. It is merged before any code.
4. **Implementation.** One branch and one PR per issue. The PR template links the issue and reports each "done when" check.
5. **CI.** Every PR runs `./scripts/verify.sh` and the `api-postgres` job (API tests on PostgreSQL 16). Both are part of the gate. Red CI is not reviewed.
6. **Merge.** A human merges. Agents never merge.
7. **Escapes.** When a bug or an agent mistake gets past the flow, add an entry to `docs/HARNESS_EVOLUTION.md` and a check (lint, test, hook) that would have caught it.

## When a spec is required

A spec PR comes first when the change touches any of:

- the public API contract (routes, request or response models);
- the data model or migrations;
- a security invariant (signing, idempotency, authentication, secrets);
- more than one of `apps/api`, `apps/web` and `packages/*`.

Everything else goes straight to an implementation PR.

## Handing an issue to an agent

From the repository root, in any agent that reads `AGENTS.md` (Claude Code reads it through `CLAUDE.md`; Antigravity through the plugin):

```text
Work on issue #N. Follow AGENTS.md and CONTRIBUTING.md. Open a PR; do not merge.
```

The agent reads the issue with `gh issue view N`. If the issue is ambiguous, the answer belongs in the issue, not only in the chat, so the next agent sees it.

## Labels

| Label | Meaning |
| :--- | :--- |
| `agent-task` | Written with the Agent task form; ready to pick up unless also `needs-decision`. |
| `needs-decision` | Blocked on a human choice described in the issue. |
| `security`, `reliability`, `testing`, `harness` | Area. |

## Running the checks locally

```bash
uv sync --directory apps/api
npm ci
./scripts/verify.sh
```

The API tests use SQLite by default, and `verify.sh` reports the PostgreSQL stage as skipped. To run both, as CI does between its `verify` and `api-postgres` jobs, point `TEST_DATABASE_URL` at an empty, migrated PostgreSQL database. Its tables are truncated before every test, so never point it at a database you care about:

```bash
export DATABASE_URL=postgresql+asyncpg://hookpilot:hookpilot@localhost:5432/hookpilot_test
uv run --directory apps/api alembic upgrade head
TEST_DATABASE_URL=$DATABASE_URL ./scripts/verify.sh
```
