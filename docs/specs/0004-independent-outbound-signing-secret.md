# Spec 0004: Independent Outbound Signing Secret

- **Status:** Proposed
- **Date:** 2026-12-07
- **Owner:** HookPilot API
- **Issue:** #2

---

## 1. Problem & User Workflow

Each endpoint has one secret, `endpoints.signing_secret`. HookPilot uses it twice:

- **Inbound:** `POST /api/v1/ingest/{slug}` verifies the producer's `X-HookPilot-Signature` against it (`api/routes/ingest.py`).
- **Outbound:** the delivery worker signs requests to `target_url` with it (`services/delivery.py`, `_build_outbound_request`).

The destination must hold the secret to verify deliveries, so it can also sign requests that `/ingest/{slug}` accepts as coming from the producer. Producer and destination are usually different parties and must not share a credential.

**Workflow after this change:**

1. The operator creates an endpoint (`createEndpoint`) and receives two secrets once: `signing_secret` for the producer and `outbound_secret` for the destination.
2. The producer signs webhooks with `signing_secret`, as today.
3. HookPilot signs each delivery with `outbound_secret`. The destination verifies with it and never sees `signing_secret`.
4. Each secret rotates on its own route, with its own grace period.
5. For endpoints created before this change, the destination already knows `signing_secret`. The operator sees `outbound_shares_inbound_secret: true` and rotates the inbound secret with the producer (section 2.4).

---

## 2. Data Model & API Contracts

### 2.1 `endpoints` table

New columns (migration `0003_outbound_signing_secret`):

| Column | Type | Null | Meaning |
| :--- | :--- | :--- | :--- |
| `outbound_secret` | `String(128)` | not null | Active key for outbound signatures |
| `outbound_previous_secret` | `String(128)` | null | Previous outbound key during the grace period |
| `outbound_previous_secret_expires_at` | `DateTime(timezone=True)` | null | End of the outbound grace period |

The existing columns `signing_secret`, `previous_secret` and `previous_secret_expires_at` keep their names and now mean inbound only. Renaming them would change the API contract and the producer-facing docs for no behavioural gain.

New outbound secrets use the prefix `whout_` (inbound keeps `whsec_`), so a leaked value shows which direction it belongs to. `generate_signing_secret()` gains a prefix parameter.

### 2.2 Migration path for existing endpoints

`0003_outbound_signing_secret`:

1. Add the three columns, `outbound_secret` nullable.
2. Backfill `outbound_secret = signing_secret` for every existing row.
3. Set `outbound_secret` to `NOT NULL`.

`downgrade()` drops the three columns. Deliveries then go back to signing with `signing_secret`, which for backfilled rows is the same value.

Why copy instead of generating a fresh outbound secret: the destination of an existing endpoint already holds `signing_secret`. A fresh outbound secret would break every receiver on deploy and still leave the destination able to forge inbound webhooks. Only rotating the **inbound** secret closes the gap, and that needs the producer, so it stays a human step (section 4). Copying keeps receivers working until then.

Endpoints created after the migration get two independent secrets from `secrets.token_hex` and never share a value.

### 2.3 Outbound signature header

- Signature format is unchanged: `v1=<hex(HMAC-SHA256(outbound_secret, "{timestamp}.{raw_body}"))>`.
- Outside an outbound grace period, `X-HookPilot-Signature` carries exactly one signature, byte-identical in format to today.
- During an outbound grace period (`now < outbound_previous_secret_expires_at`), the header carries two signatures separated by a single space: `v1=<sig with outbound_secret> v1=<sig with outbound_previous_secret>`. A receiver accepts the delivery if any listed signature verifies with its key. Standard Webhooks uses the same space-separated list. It lets the destination switch keys at any point inside the window.
- After expiry, only the new secret signs. The expired value is not cleared by a background job; the worker ignores it based on the timestamp, as ingest already does for `previous_secret`.

### 2.4 API changes (`/api/v1`)

| Operation ID | Method & Path | Change |
| :--- | :--- | :--- |
| `createEndpoint` | `POST /endpoints` | Response `EndpointCreatedResponse` adds `outbound_secret: str`, returned once |
| `listEndpoints`, `getEndpoint`, `updateEndpoint`, `resetEndpointCircuit` | (unchanged paths) | `EndpointRead` adds the fields below |
| `rotateEndpointSecret` | `POST /endpoints/{endpoint_id}/rotate-secret` | Shape unchanged; rotates the inbound secret only |
| `rotateEndpointOutboundSecret` | `POST /endpoints/{endpoint_id}/rotate-outbound-secret` | **New.** Body `SecretRotateRequest` (`grace_period_seconds`, 0–86400, default 3600). Response `OutboundSecretRotateResponse`. `404` if the endpoint does not exist |

Fields added to `EndpointRead`:

- `outbound_secret_preview: str`: `mask_secret(outbound_secret)`.
- `has_previous_outbound_secret: bool`
- `previous_outbound_secret_expires_at: datetime | None`
- `outbound_shares_inbound_secret: bool`: true when `outbound_secret` or a non-expired `outbound_previous_secret` equals `signing_secret` or a non-expired `previous_secret`. Compared with `hmac.compare_digest`. True for every backfilled endpoint until its inbound secret is rotated without grace, or its grace expires.

`OutboundSecretRotateResponse`:

```text
endpoint_id: UUID
outbound_secret: str              # raw, returned once
outbound_secret_preview: str
previous_outbound_secret_expires_at: datetime | None
```

`secret_preview` keeps meaning the inbound secret. The raw value of either secret is returned only by `createEndpoint` and by its own rotate route.

### 2.5 Other code touched

- `services/delivery.py`: `_build_outbound_request` signs with `outbound_secret` (and `outbound_previous_secret` inside its window).
- `api/routes/simulator.py`: the `chaos-demo` endpoint is created with both secrets.
- `apps/web` control plane: the creation banner shows both one-time secrets, labelled "producer (inbound)" and "destination (outbound)". Types come from `@hookpilot/api-client` after `npm run contract:sync`.

---

## 3. Hard Invariants

1. **Direction separation.** Ingest verifies only against `signing_secret` and, inside its window, `previous_secret`. Delivery signs only with `outbound_secret` and, inside its window, `outbound_previous_secret`. No code path reads a secret of the other direction.
2. **Independence for new endpoints.** For any endpoint created by `createEndpoint` or the simulator after the migration, `outbound_secret != signing_secret`, and an outbound `X-HookPilot-Signature` does not verify against the inbound secrets.
3. **Rotations are independent.** `rotateEndpointSecret` does not change any `outbound_*` column; `rotateEndpointOutboundSecret` does not change `signing_secret`, `previous_secret` or `previous_secret_expires_at`.
4. **Grace bounds.** A previous secret, in either direction, is used only while `now < *_expires_at`. With `grace_period_seconds = 0` the previous value and its expiry are set to `NULL`.
5. **No secret disclosure.** `GET` routes never return a raw secret, only masked previews and booleans. Logs never contain raw secrets.
6. **Legacy endpoints are visible.** Every endpoint where outbound and inbound share a live value reports `outbound_shares_inbound_secret: true`.
7. **Existing invariants still hold:** constant-time comparison and ±300 s timestamp tolerance on ingest (Spec 0001, §3.1).

---

## 4. Autonomy vs. Human-in-the-Loop Boundaries

- **Autonomous:** generating both secrets at creation, the backfill in the migration, choosing which outbound signatures to send based on the grace window, verifying inbound signatures.
- **Human-in-the-Loop:**
  - Rotating the outbound secret (`rotateEndpointOutboundSecret`): the operator must hand the new value to the destination before the grace period ends.
  - Rotating the inbound secret of a legacy endpoint (`rotateEndpointSecret`) to clear `outbound_shares_inbound_secret`: needs the producer. HookPilot surfaces the flag but never rotates or disables an endpoint on its own, since that would break a live integration.
  - Choosing grace periods for either rotation.

---

## 5. Deterministic Verification Oracles

`pytest` (SQLite and the `api-postgres` job):

- **Issue #2 oracle:** create an endpoint, ingest a valid event, process deliveries with a capturing transport; assert the captured `X-HookPilot-Signature` does **not** verify with `verify_signature(active_secret=signing_secret, ...)` and **does** verify with `outbound_secret`.
- A request to `/ingest/{slug}` signed with `outbound_secret` returns `401`.
- `createEndpoint` returns two different raw secrets with prefixes `whsec_` and `whout_`; `getEndpoint` returns neither raw value, and `outbound_shares_inbound_secret` is `false`.
- `rotateEndpointOutboundSecret` with grace: the next delivery header holds two space-separated `v1=` signatures, one per secret; with the clock past expiry, one signature. With `grace_period_seconds = 0`: one signature immediately and `has_previous_outbound_secret` is `false`.
- Each rotation leaves the other direction's columns unchanged (invariant 3).
- `rotateEndpointOutboundSecret` on an unknown ID returns `404`.
- Migration test: on a database at `0002_phase2_schema_drift` with an endpoint row, `alembic upgrade head` sets `outbound_secret == signing_secret` and the API reports `outbound_shares_inbound_secret: true`; after `rotateEndpointSecret` with `grace_period_seconds = 0` it reports `false`. `alembic downgrade 0002_phase2_schema_drift` succeeds.
- Chaos simulator scenarios still pass with the `chaos-demo` endpoint carrying two secrets.

Gates:

- `npm run contract:sync` produces the new fields and `rotateEndpointOutboundSecret` in `packages/api-client`; the drift check is clean.
- `./scripts/verify.sh` passes and the `api-postgres` CI job is green.
- Browser QA (`browser-qa` runbook): creating an endpoint shows both one-time secrets, and neither appears after a reload.

---

## 6. Out of Scope

- Asymmetric (Ed25519) outbound signatures, which would remove the need to share any outbound secret with the destination.
- Encrypting secrets at rest.
- A receiver-side verification library.
