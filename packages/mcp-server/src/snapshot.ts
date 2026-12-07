import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { createApiClient } from "@hookpilot/api-client";
import type {
  ContractStatus,
  HarnessInventory,
  HookPilotSnapshot,
  RuntimeTelemetry,
} from "./types.js";

function safeListDir(dirPath: string): string[] {
  if (!existsSync(dirPath)) return [];
  return readdirSync(dirPath)
    .filter((name) => !name.startsWith("."))
    .sort();
}

export function inspectHarness(repoRoot: string): HarnessInventory {
  const pluginDir = path.join(repoRoot, ".agents", "plugins", "hookpilot");
  let pluginName = "hookpilot";
  let pluginVersion = "0.3.0";

  const manifestPath = path.join(pluginDir, "plugin.json");
  if (existsSync(manifestPath)) {
    try {
      const manifest = JSON.parse(readFileSync(manifestPath, "utf-8")) as {
        name?: string;
        version?: string;
      };
      if (manifest.name) pluginName = manifest.name;
      if (manifest.version) pluginVersion = manifest.version;
    } catch {
      // Keep defaults if manifest cannot be parsed.
    }
  }

  let hooks: string[] = [];
  const hooksPath = path.join(pluginDir, "hooks.json");
  if (existsSync(hooksPath)) {
    try {
      const parsed = JSON.parse(readFileSync(hooksPath, "utf-8")) as Record<string, unknown>;
      hooks = Object.keys(parsed).sort();
    } catch {
      hooks = [];
    }
  }

  return {
    pluginName,
    pluginVersion,
    rulesFiles: safeListDir(path.join(pluginDir, "rules")),
    skills: safeListDir(path.join(pluginDir, "skills")),
    agents: safeListDir(path.join(pluginDir, "agents")).map((f) => f.replace(/\.md$/, "")),
    hooks,
    adrs: safeListDir(path.join(repoRoot, "docs", "adrs")).filter((f) => f.endsWith(".md")),
    specs: safeListDir(path.join(repoRoot, "docs", "specs")).filter(
      (f) => f.endsWith(".md") && f !== "README.md",
    ),
    workflows: safeListDir(path.join(repoRoot, "workflows")).filter((f) => f.endsWith(".py")),
  };
}

export function inspectContract(repoRoot: string): ContractStatus {
  const openapiPath = path.join(repoRoot, "packages", "api-client", "openapi.json");
  const schemaDtsPath = path.join(repoRoot, "packages", "api-client", "src", "schema.d.ts");
  const openapiExists = existsSync(openapiPath);
  const schemaDtsExists = existsSync(schemaDtsPath);

  if (!openapiExists) {
    return {
      openapiExists: false,
      schemaDtsExists,
      openapiVersion: null,
      operationCount: 0,
      paths: [],
    };
  }

  try {
    const parsed = JSON.parse(readFileSync(openapiPath, "utf-8")) as {
      openapi?: string;
      paths?: Record<string, Record<string, unknown>>;
    };
    const pathKeys = Object.keys(parsed.paths ?? {}).sort();
    let operationCount = 0;
    for (const p of pathKeys) {
      const methods = parsed.paths?.[p] ?? {};
      operationCount += Object.keys(methods).filter((m) =>
        ["get", "post", "put", "patch", "delete"].includes(m.toLowerCase()),
      ).length;
    }
    return {
      openapiExists: true,
      schemaDtsExists,
      openapiVersion: parsed.openapi ?? null,
      operationCount,
      paths: pathKeys,
    };
  } catch {
    return {
      openapiExists: true,
      schemaDtsExists,
      openapiVersion: null,
      operationCount: 0,
      paths: [],
    };
  }
}

function offlineRuntime(apiBaseUrl: string): RuntimeTelemetry {
  return {
    reachable: false,
    apiBaseUrl,
    healthStatus: null,
    databaseStatus: null,
    totalEvents: 0,
    deliveredCount: 0,
    deadLetterCount: 0,
    successRatePct: null,
    latencyP50Ms: null,
    latencyP95Ms: null,
    openDriftAlerts: 0,
    openCircuitBreakers: 0,
    alerts: [],
  };
}

export async function inspectRuntime(apiBaseUrl: string): Promise<RuntimeTelemetry> {
  const client = createApiClient(apiBaseUrl);
  const signal = AbortSignal.timeout(2000);

  try {
    const healthRes = await client.GET("/api/v1/health", { signal });
    if (!healthRes.data) {
      return offlineRuntime(apiBaseUrl);
    }

    const [overviewRes, driftRes] = await Promise.all([
      client.GET("/api/v1/telemetry/overview", { signal }),
      client.GET("/api/v1/drift/alerts", {
        params: { query: { status: "open", limit: 10 } },
        signal,
      }),
    ]);

    const overview = overviewRes.data;
    return {
      reachable: true,
      apiBaseUrl,
      healthStatus: healthRes.data.status,
      databaseStatus: healthRes.data.database,
      totalEvents: overview?.total_events ?? 0,
      deliveredCount: overview?.delivered_count ?? 0,
      deadLetterCount: overview?.dead_letter_count ?? 0,
      successRatePct: overview?.success_rate_pct ?? null,
      latencyP50Ms: overview?.latency_p50_ms ?? null,
      latencyP95Ms: overview?.latency_p95_ms ?? null,
      openDriftAlerts: overview?.open_drift_alerts ?? 0,
      openCircuitBreakers: overview?.open_circuit_breakers ?? 0,
      alerts: driftRes.data?.items ?? [],
    };
  } catch {
    return offlineRuntime(apiBaseUrl);
  }
}

export async function buildSnapshot(
  repoRoot: string,
  apiBaseUrl: string,
  lastMessage?: string,
): Promise<HookPilotSnapshot> {
  const [contract, harness, runtime] = await Promise.all([
    Promise.resolve(inspectContract(repoRoot)),
    Promise.resolve(inspectHarness(repoRoot)),
    inspectRuntime(apiBaseUrl),
  ]);

  return {
    generatedAt: new Date().toISOString(),
    repoRoot,
    contract,
    harness,
    runtime,
    ...(lastMessage ? { lastMessage } : {}),
  };
}

export async function triggerChaosSimulation(apiBaseUrl: string): Promise<string> {
  const client = createApiClient(apiBaseUrl);
  try {
    const res = await client.POST("/api/v1/simulator/run", {
      body: {
        scenarios: ["valid", "duplicate", "bad_signature", "stale_timestamp", "schema_mutated"],
        process_immediately: true,
      },
      signal: AbortSignal.timeout(5000),
    });
    if (!res.data) {
      return `API unreachable at ${apiBaseUrl}. Start FastAPI with 'npm run dev:api'.`;
    }
    const accepted = res.data.outcomes.filter((o) => o.accepted).length;
    const rejected = res.data.outcomes.filter((o) => !o.accepted).length;
    return `Chaos simulation completed on ${res.data.endpoint_slug}: ${accepted} accepted, ${rejected} rejected (401).`;
  } catch {
    return `API unreachable at ${apiBaseUrl}. Start FastAPI with 'npm run dev:api'.`;
  }
}

export async function acknowledgeDriftAlert(apiBaseUrl: string, alertId: string): Promise<string> {
  const client = createApiClient(apiBaseUrl);
  try {
    const res = await client.POST("/api/v1/drift/alerts/{alert_id}/acknowledge", {
      params: { path: { alert_id: alertId } },
      signal: AbortSignal.timeout(3000),
    });
    if (!res.data) {
      return `Could not acknowledge drift alert ${alertId}.`;
    }
    return `Drift alert ${res.data.id} marked as ${res.data.status}.`;
  } catch {
    return `Could not acknowledge drift alert ${alertId}.`;
  }
}
