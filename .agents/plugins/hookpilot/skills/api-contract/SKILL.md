---
name: api-contract
description: Synchronize FastAPI OpenAPI specifications with the generated TypeScript SDK in packages/api-client and verify zero contract drift. Use whenever adding, modifying, or removing FastAPI endpoints or Pydantic schemas.
---

# API Contract Synchronization (`FastAPI` -> `@hookpilot/api-client`)

HookPilot uses FastAPI as the single source of truth for API contracts. Frontend code consumes backend types strictly from `@hookpilot/api-client`.

## Procedure

1. Ensure every FastAPI route declares an explicit `response_model` and stable `operation_id` (e.g. `operation_id="getHealth"`).
2. Export the OpenAPI schema and regenerate TypeScript types from the repository root:
   ```bash
   npm run contract:sync
   ```
3. Verify zero drift between `apps/api`, `packages/api-client/openapi.json`, and `packages/api-client/src/schema.d.ts`:
   ```bash
   ./scripts/check-contract.sh
   ```
4. Typecheck both `@hookpilot/api-client` and `@hookpilot/web`:
   ```bash
   npm --workspace @hookpilot/api-client run typecheck
   npm --workspace @hookpilot/web run typecheck
   ```

## Guardrails

- Never edit `packages/api-client/openapi.json` or `packages/api-client/src/schema.d.ts` by hand.
- If `contract_drift_stop` blocks completion on `Stop`, run `npm run contract:sync` and `./scripts/verify.sh`.
