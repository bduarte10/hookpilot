---
name: browser-qa
description: Execute closed-loop end-to-end browser QA for HookPilot using the Browser Subagent and Chrome DevTools MCP (functional UI flows, console/network cleanliness, accessibility, LCP, and memory leak checks).
---

# Closed-Loop Browser & Chrome DevTools QA

Use this procedure before declaring any UI-facing phase complete.

## Preconditions

- Start PostgreSQL (`docker compose up -d`), FastAPI (`npm run dev:api`), and Next.js (`npm run dev:web`).
- Confirm `./scripts/verify.sh` passes before running browser checks.

## Verification Checklist

1. **Critical E2E Flows (Browser Subagent)**:
   - Open `http://localhost:3000`.
   - Verify runtime health badge renders `Healthy` with PostgreSQL `connected`.
   - For Phase 1+: trigger chaotic webhook simulation, inspect live SSE stream, verify Schema Drift alert renders the exact diff, and execute a DLQ Replay from the UI.
2. **Console & Network Cleanliness (Chrome DevTools MCP)**:
   - Zero uncaught `console.error` or unhandled page exceptions.
   - Zero unexpected HTTP `4xx`/`5xx` network responses during happy-path flows.
3. **Accessibility (`a11y-debugging`)**:
   - Semantic landmarks (`main`, `header`, `section`), keyboard navigation focus visibility, accessible button/region labels, and sufficient contrast.
4. **Core Web Vitals & Memory (`debug-optimize-lcp`, `memory-leak-debugging`)**:
   - Measure LCP on the main dashboard route.
   - Confirm live event streaming / polling does not leak retained DOM nodes or event listeners across refreshes/streams.

## Failure Handling

- Fix any regression in `apps/web` or `apps/api`, re-run `./scripts/verify.sh`, and re-verify in the browser until every gate passes.
