---
name: fde-spec
description: Author a Forward Deployed Engineer (FDE) phase or feature specification in docs/specs/ with clear invariants, autonomy vs. human-in-the-loop boundaries, and deterministic verification oracles before writing code.
---

# FDE Spec-First Authoring

Every non-trivial feature or phase in HookPilot begins with a concise spec in `docs/specs/<phase-or-feature>.md`.

## Required Sections

1. **Problem & User Workflow**: What real customer/integration pain this solves and the end-to-end UX flow.
2. **Data Model & API Contracts**: Tables, migrations, endpoints, `operation_id`s, and failure codes.
3. **Hard Invariants**: Formal properties that must always hold (e.g., idempotency under concurrent duplicates, constant-time HMAC validation, bounded retry backoff).
4. **Autonomy vs. Human-in-the-Loop Boundaries**:
   - What HookPilot/agents decide automatically (retries, schema diff classification, drift alerts).
   - What requires explicit human approval (DLQ bulk replay after breaking schema drift, secret rotation, public contract changes).
5. **Deterministic Verification Oracles**: Exact tests (`pytest`, property/concurrency tests), contract checks, and Browser/DevTools QA assertions required to mark the spec done.
