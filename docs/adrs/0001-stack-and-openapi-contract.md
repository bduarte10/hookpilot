# ADR 0001: Full-Stack Architecture and Zero-Drift OpenAPI Contract

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

HookPilot combines a TypeScript/Next.js Control Plane UI with a Python/FastAPI backend backed by PostgreSQL. In multi-language monorepos built by autonomous agents, backend DTOs and frontend TypeScript types frequently drift out of sync, causing runtime bugs that unit tests miss when each side mocks the other.

## Decision

1. **Backend:** Python 3.13 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 Async + Alembic + PostgreSQL 16.
2. **Frontend:** Next.js 15 App Router + strict TypeScript + Tailwind CSS v4.
3. **Package Management:** npm workspaces for JS/TS (`apps/web`, `packages/*`) and `uv` pinned to Python 3.13 (`apps/api/.python-version`).
4. **Single Source of Truth Contract:**
   - FastAPI exports a deterministic OpenAPI JSON schema (`apps/api/scripts/export_openapi.py`) into `packages/api-client/openapi.json`.
   - `openapi-typescript` generates `packages/api-client/src/schema.d.ts`, consumed by `apps/web` via `openapi-fetch`.
   - `./scripts/check-contract.sh` fails if either `openapi.json` or `schema.d.ts` drifts from the FastAPI app.

## Consequences

- Agents never hand-write backend DTO interfaces in TypeScript.
- Any API route or Pydantic schema modification is immediately verified against the frontend build via `tsc --noEmit` and `next build`.
- Slight overhead when changing API shapes (`npm run contract:sync`), fully automated and enforced by the `Stop` hook.
