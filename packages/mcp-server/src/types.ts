export interface HarnessInventory {
  pluginName: string;
  pluginVersion: string;
  rulesFiles: string[];
  skills: string[];
  agents: string[];
  hooks: string[];
  adrs: string[];
  specs: string[];
  workflows: string[];
}

export interface ContractStatus {
  openapiExists: boolean;
  schemaDtsExists: boolean;
  openapiVersion: string | null;
  operationCount: number;
  paths: string[];
}

export interface RuntimeDriftAlert {
  id: string;
  event_type: string;
  severity: "breaking" | "additive";
  status: "open" | "acknowledged" | "baseline_updated";
  diffs: Array<{
    path: string;
    change_type: string;
    expected_type?: string | null;
    actual_type?: string | null;
  }>;
}

export interface RuntimeTelemetry {
  reachable: boolean;
  apiBaseUrl: string;
  healthStatus: string | null;
  databaseStatus: string | null;
  totalEvents: number;
  deliveredCount: number;
  deadLetterCount: number;
  successRatePct: number | null;
  latencyP50Ms: number | null;
  latencyP95Ms: number | null;
  openDriftAlerts: number;
  openCircuitBreakers: number;
  alerts: RuntimeDriftAlert[];
}

export interface HookPilotSnapshot {
  generatedAt: string;
  repoRoot: string;
  contract: ContractStatus;
  harness: HarnessInventory;
  runtime: RuntimeTelemetry;
  lastMessage?: string;
}
