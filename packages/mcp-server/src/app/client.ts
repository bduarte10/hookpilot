import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";
import { z } from "zod";
import type { HookPilotSnapshot } from "../types.js";

const snapshotSchema = z.object({
  generatedAt: z.string(),
  repoRoot: z.string(),
  contract: z.object({
    openapiExists: z.boolean(),
    schemaDtsExists: z.boolean(),
    openapiVersion: z.string().nullable(),
    operationCount: z.number(),
    paths: z.array(z.string()),
  }),
  harness: z.object({
    pluginName: z.string(),
    pluginVersion: z.string(),
    rulesFiles: z.array(z.string()),
    skills: z.array(z.string()),
    agents: z.array(z.string()),
    hooks: z.array(z.string()),
    adrs: z.array(z.string()),
    specs: z.array(z.string()),
    workflows: z.array(z.string()),
  }),
  runtime: z.object({
    reachable: z.boolean(),
    apiBaseUrl: z.string(),
    healthStatus: z.string().nullable(),
    databaseStatus: z.string().nullable(),
    totalEvents: z.number(),
    deliveredCount: z.number(),
    deadLetterCount: z.number(),
    successRatePct: z.number().nullable(),
    latencyP50Ms: z.number().nullable(),
    latencyP95Ms: z.number().nullable(),
    openDriftAlerts: z.number(),
    openCircuitBreakers: z.number(),
    alerts: z.array(
      z.object({
        id: z.string(),
        endpoint_id: z.string(),
        event_id: z.string(),
        event_type: z.string(),
        severity: z.enum(["breaking", "additive"]),
        status: z.enum(["open", "acknowledged", "baseline_updated"]),
        created_at: z.string(),
        resolved_at: z.string().nullable(),
        diffs: z.array(
          z.object({
            path: z.string(),
            change_type: z.enum(["type_changed", "removed", "added"]),
            expected_type: z.string().nullable().optional(),
            actual_type: z.string().nullable().optional(),
          }),
        ),
      }),
    ),
  }),
  lastMessage: z.string().optional(),
});

const app = new App({ name: "HookPilot", version: "0.1.0" }, {});

let currentSnapshot: HookPilotSnapshot | null = null;
let isBusy = false;
let errorBanner: string | null = null;

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function makeBadge(label: string, tone: "ok" | "warn" | "danger" | "neutral"): HTMLSpanElement {
  return el("span", tone === "neutral" ? "badge" : `badge ${tone}`, label);
}

function makeKpi(label: string, value: string): HTMLDivElement {
  const box = el("div", "kpi");
  box.append(el("div", "kpi-label", label), el("div", "kpi-val", value));
  return box;
}

function parseSnapshot(result: { structuredContent?: Record<string, unknown> }): HookPilotSnapshot | null {
  const parsed = snapshotSchema.safeParse(result.structuredContent);
  return parsed.success ? parsed.data : null;
}

async function callToolAndRender(name: string, args: Record<string, unknown> = {}): Promise<void> {
  isBusy = true;
  errorBanner = null;
  render();
  try {
    const result = await app.callServerTool({ name, arguments: args });
    const next = parseSnapshot(result);
    if (next) currentSnapshot = next;
  } catch (err) {
    errorBanner = err instanceof Error ? err.message : "Failed to call HookPilot MCP tool.";
  } finally {
    isBusy = false;
    render();
  }
}

function render(): void {
  const root = document.getElementById("app");
  if (!root) return;
  root.replaceChildren();

  if (!currentSnapshot) {
    root.append(el("div", "card", "Waiting for HookPilot snapshot..."));
    return;
  }

  const snap = currentSnapshot;
  const caps = app.getHostCapabilities();

  // Header card
  const header = el("div", "card stack");
  const topRow = el("div", "row");
  const titleWrap = el("div");
  titleWrap.append(
    el("h1", "title", "HookPilot Harness & Control Plane"),
    el("p", "subtitle", `Plugin v${snap.harness.pluginVersion} · OpenAPI ${snap.contract.openapiVersion ?? "n/a"}`),
  );

  const badges = el("div", "row");
  badges.append(
    makeBadge(
      snap.contract.openapiExists && snap.contract.schemaDtsExists
        ? `Contract OK (${snap.contract.operationCount} ops)`
        : "Contract Missing",
      snap.contract.openapiExists && snap.contract.schemaDtsExists ? "ok" : "danger",
    ),
    makeBadge(
      snap.runtime.reachable
        ? `API ${snap.runtime.healthStatus ?? "ok"}`
        : "API Standby",
      snap.runtime.reachable ? "ok" : "warn",
    ),
  );
  topRow.append(titleWrap, badges);

  const actions = el("div", "row");
  const btnRefresh = el("button", "btn", isBusy ? "Working..." : "Refresh Snapshot");
  btnRefresh.disabled = isBusy;
  btnRefresh.addEventListener("click", () => void callToolAndRender("get_harness_snapshot"));
  actions.append(btnRefresh);

  if (snap.runtime.reachable) {
    const btnChaos = el("button", "btn primary", "Run Chaos Simulation");
    btnChaos.disabled = isBusy;
    btnChaos.addEventListener("click", () => void callToolAndRender("run_chaos_from_app"));
    actions.append(btnChaos);
  }

  if (caps?.message) {
    const btnSend = el("button", "btn", "Send Diagnosis to Chat");
    btnSend.disabled = isBusy;
    btnSend.addEventListener("click", () => {
      const summary = [
        `HookPilot Snapshot: ${snap.contract.operationCount} OpenAPI ops,`,
        `${snap.harness.skills.length} skills, ${snap.harness.hooks.length} hooks,`,
        snap.runtime.reachable
          ? `${snap.runtime.totalEvents} events, ${snap.runtime.openDriftAlerts} open drift alerts, ${snap.runtime.deadLetterCount} DLQ.`
          : "local FastAPI currently offline.",
      ].join(" ");
      void app.sendMessage({ role: "user", content: [{ type: "text", text: summary }] });
    });
    actions.append(btnSend);
  }

  header.append(topRow, actions);
  if (errorBanner) {
    header.append(makeBadge(`Error: ${errorBanner}`, "danger"));
  }
  if (snap.lastMessage) {
    header.append(el("div", "muted", snap.lastMessage));
  }
  root.append(header);

  // Runtime Telemetry card
  const telemetryCard = el("div", "card");
  telemetryCard.append(el("h2", "section-label", "Live Runtime Telemetry"));
  if (!snap.runtime.reachable) {
    telemetryCard.append(
      el(
        "div",
        "muted",
        `Local FastAPI not reachable at ${snap.runtime.apiBaseUrl}. Run 'npm run dev:api' to inspect live webhook telemetry and trigger chaos simulations.`,
      ),
    );
  } else {
    const grid = el("div", "grid");
    grid.append(
      makeKpi(
        "Success Rate",
        snap.runtime.successRatePct !== null ? `${snap.runtime.successRatePct.toFixed(1)}%` : "—",
      ),
      makeKpi(
        "Latency p95",
        snap.runtime.latencyP95Ms !== null ? `${snap.runtime.latencyP95Ms.toFixed(1)} ms` : "—",
      ),
      makeKpi("Open Drifts", String(snap.runtime.openDriftAlerts)),
      makeKpi("DLQ Events", String(snap.runtime.deadLetterCount)),
    );
    telemetryCard.append(grid);
  }
  root.append(telemetryCard);

  // Open Schema Drift alerts
  if (snap.runtime.alerts.length > 0) {
    const driftCard = el("div", "card");
    driftCard.append(el("h2", "section-label", "Open Schema Drift Alerts"));
    const list = el("ul", "list");
    for (const alert of snap.runtime.alerts) {
      const li = el("li", "item stack");
      const row = el("div", "row");
      const left = el("div", "row");
      left.append(
        el("span", "mono", alert.event_type),
        makeBadge(alert.severity, alert.severity === "breaking" ? "danger" : "warn"),
      );
      const ackBtn = el("button", "btn", "Acknowledge");
      ackBtn.disabled = isBusy;
      ackBtn.addEventListener(
        "click",
        () => void callToolAndRender("acknowledge_drift_from_app", { alertId: alert.id }),
      );
      row.append(left, ackBtn);
      li.append(row);

      const diffSummary = alert.diffs
        .map((d) => `${d.path}: ${d.change_type} (${d.expected_type ?? "—"} -> ${d.actual_type ?? "—"})`)
        .join(" | ");
      li.append(el("div", "mono muted", diffSummary));
      list.append(li);
    }
    driftCard.append(list);
    root.append(driftCard);
  }

  // Harness Inventory card
  const harnessCard = el("div", "card stack");
  harnessCard.append(el("h2", "section-label", "Antigravity Agentic Harness Inventory"));
  const invGrid = el("div", "grid");
  invGrid.append(
    makeKpi("Skills", String(snap.harness.skills.length)),
    makeKpi("Hooks", String(snap.harness.hooks.length)),
    makeKpi("ADRs / Specs", `${snap.harness.adrs.length} / ${snap.harness.specs.length}`),
    makeKpi("Workflows", String(snap.harness.workflows.length)),
  );
  harnessCard.append(invGrid);

  const chipWrap = el("div", "chips");
  for (const s of snap.harness.skills) chipWrap.append(el("span", "chip", `skill:${s}`));
  for (const h of snap.harness.hooks) chipWrap.append(el("span", "chip", `hook:${h}`));
  for (const w of snap.harness.workflows) chipWrap.append(el("span", "chip", `workflow:${w}`));
  harnessCard.append(chipWrap);
  root.append(harnessCard);
}

// Register handlers BEFORE connect() so no host notification is missed.
app.ontoolinput = () => {
  isBusy = true;
  render();
};

app.ontoolresult = (result) => {
  isBusy = false;
  const parsed = parseSnapshot(result);
  if (parsed) {
    currentSnapshot = parsed;
  }
  render();
};

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

async function boot(): Promise<void> {
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (!currentSnapshot) {
    await callToolAndRender("get_harness_snapshot");
  }
}

void boot();
