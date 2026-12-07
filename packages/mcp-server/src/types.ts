import type { components } from "@hookpilot/api-client";

export type RuntimeDriftAlert = components["schemas"]["SchemaDriftAlertRead"];

export type HarnessInventory = {
  pluginName: string;
  pluginVersion: string;
  rulesFiles: string[];
  skills: string[];
  agents: string[];
  hooks: string[];
  adrs: string[];
  specs: string[];
  workflows: string[];
};

export type ContractStatus = {
  openapiExists: boolean;
  schemaDtsExists: boolean;
  openapiVersion: string | null;
  operationCount: number;
  paths: string[];
};

export type RuntimeTelemetry = {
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
};

export type HookPilotSnapshot = {
  generatedAt: string;
  repoRoot: string;
  contract: ContractStatus;
  harness: HarnessInventory;
  runtime: RuntimeTelemetry;
  lastMessage?: string;
};
