import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import type {
  ContractStatus,
  HarnessInventory,
  HookPilotSnapshot,
  RuntimeDriftAlert,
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
  let pluginVersion = "0.1.0";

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

async function fetchJsonWithTimeout<T>(url: string, init?: RequestInit): Promise<T | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 2000);
  try {
    const res = await fetch(url, { ...init, signal: controller.signal });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function inspectRuntime(apiBaseUrl: string): Promise<RuntimeTelemetry> {
  const health = await fetchJsonWithTimeout<{ status?: string; database?: string }>(
    `${apiBaseUrl}/api/v1/health`,
  );

  if (!health) {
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

  const [overview, drift] = await Promise.all([
    fetchJsonWithTimeout<{
      total_events: number;
      delivered_count: number;
      dead_letter_count: number;
      success_rate_pct: number;
      latency_p50_ms: number | null;
      latency_p95_ms: number | null;
      open_drift_alerts: number;
      open_circuit_breakers: number;
    }>(`${apiBaseUrl}/api/v1/telemetry/overview`),
    fetchJsonWithTimeout<{ items: RuntimeDriftAlert[] }>(
      `${apiBaseUrl}/api/v1/drift/alerts?status=open&limit=10`,
    ),
  ]);

  return {
    reachable: true,
    apiBaseUrl,
    healthStatus: health.status ?? "ok",
    databaseStatus: health.database ?? "unknown",
    totalEvents: overview?.total_events ?? 0,
    deliveredCount: overview?.delivered_count ?? 0,
    deadLetterCount: overview?.dead_letter_count ?? 0,
    successRatePct: overview?.success_rate_pct ?? null,
    latencyP50Ms: overview?.latency_p50_ms ?? null,
    latencyP95Ms: overview?.latency_p95_ms ?? null,
    openDriftAlerts: overview?.open_drift_alerts ?? 0,
    openCircuitBreakers: overview?.open_circuit_breakers ?? 0,
    alerts: drift?.items ?? [],
  };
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
  const res = await fetchJsonWithTimeout<{
    endpoint_slug: string;
    outcomes: Array<{ accepted: boolean; deduplicated: boolean }>;
  }>(`${apiBaseUrl}/api/v1/simulator/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      scenarios: ["valid", "duplicate", "bad_signature", "stale_timestamp", "schema_mutated"],
      process_immediately: true,
    }),
  });

  if (!res) {
    return `API unreachable at ${apiBaseUrl}. Start FastAPI with 'npm run dev:api'.`;
  }
  const accepted = res.outcomes.filter((o) => o.accepted).length;
  const rejected = res.outcomes.filter((o) => !o.accepted).length;
  return `Chaos simulation completed on ${res.endpoint_slug}: ${accepted} accepted, ${rejected} rejected (401).`;
}

export async function acknowledgeDriftAlert(apiBaseUrl: string, alertId: string): Promise<string> {
  const res = await fetchJsonWithTimeout<{ id: string; status: string }>(
    `${apiBaseUrl}/api/v1/drift/alerts/${encodeURIComponent(alertId)}/acknowledge`,
    { method: "POST" },
  );
  if (!res) {
    return `Could not acknowledge drift alert ${alertId}.`;
  }
  return `Drift alert ${res.id} marked as ${res.status}.`;
}
