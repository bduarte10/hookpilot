import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListResourcesRequestSchema,
  ListToolsRequestSchema,
  ReadResourceRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import {
  acknowledgeDriftAlert,
  buildSnapshot,
  triggerChaosSimulation,
} from "./snapshot.js";
import type { HookPilotSnapshot } from "./types.js";

const APP_URI = "ui://hookpilot/control-plane.html";
const APP_MIME_TYPE = "text/html;profile=mcp-app";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");
const repoRoot = process.env.HOOKPILOT_REPO_ROOT ?? path.resolve(pkgRoot, "..", "..");
const apiBaseUrl = process.env.HOOKPILOT_API_URL ?? "http://localhost:8000";

function loadAppHtml(): string {
  const overridePath = process.env.HOOKPILOT_APP_HTML;
  const htmlPath = overridePath || path.join(pkgRoot, "dist", "control-plane.html");
  if (!existsSync(htmlPath)) {
    return "<!doctype html><html><body><p>Run npm --workspace @hookpilot/mcp-server run build first.</p></body></html>";
  }
  return readFileSync(htmlPath, "utf-8");
}

function summarizeSnapshot(snapshot: HookPilotSnapshot): string {
  const lines = [
    `HookPilot Harness & Control Plane (${snapshot.generatedAt})`,
    `- OpenAPI Contract: ${snapshot.contract.openapiExists && snapshot.contract.schemaDtsExists ? "synced" : "missing"} (${snapshot.contract.operationCount} operations across ${snapshot.contract.paths.length} paths)`,
    `- Harness: ${snapshot.harness.skills.length} skills, ${snapshot.harness.hooks.length} hooks, ${snapshot.harness.adrs.length} ADRs, ${snapshot.harness.specs.length} specs, ${snapshot.harness.workflows.length} workflows`,
  ];
  if (snapshot.runtime.reachable) {
    lines.push(
      `- Runtime API (${snapshot.runtime.apiBaseUrl}): ${snapshot.runtime.healthStatus} (DB ${snapshot.runtime.databaseStatus}), ${snapshot.runtime.totalEvents} events, ${snapshot.runtime.openDriftAlerts} open drift alerts, ${snapshot.runtime.deadLetterCount} DLQ`,
    );
  } else {
    lines.push(
      `- Runtime API (${snapshot.runtime.apiBaseUrl}): offline (start with 'npm run dev:api' for live telemetry)`,
    );
  }
  if (snapshot.lastMessage) {
    lines.push(`- Action: ${snapshot.lastMessage}`);
  }
  return lines.join("\n");
}

const server = new Server(
  {
    name: "hookpilot-mcp-server",
    version: "0.1.0",
  },
  {
    capabilities: {
      tools: {},
      resources: {},
    },
  },
);

server.setRequestHandler(ListResourcesRequestSchema, async () => ({
  resources: [
    {
      uri: APP_URI,
      name: "HookPilot Harness & Control Plane",
      description: "Interactive Antigravity MCP App for HookPilot contracts, harness, and live telemetry.",
      mimeType: APP_MIME_TYPE,
      _meta: {
        ui: {
          prefersBorder: false,
        },
      },
    },
  ],
}));

server.setRequestHandler(ReadResourceRequestSchema, async (request) => {
  if (request.params.uri !== APP_URI) {
    throw new Error(`Unknown resource URI: ${request.params.uri}`);
  }
  return {
    contents: [
      {
        uri: APP_URI,
        mimeType: APP_MIME_TYPE,
        text: loadAppHtml(),
        _meta: {
          ui: {
            prefersBorder: false,
          },
        },
      },
    ],
  };
});

server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: [
    {
      name: "open_hookpilot_dashboard",
      title: "HookPilot Control Plane",
      description:
        "Open the interactive HookPilot Harness & Control Plane MCP App showing OpenAPI contract status, harness inventory, and live webhook telemetry.",
      inputSchema: {
        type: "object",
        properties: {},
      },
      _meta: {
        ui: {
          resourceUri: APP_URI,
        },
        "com.google.antigravity/ui": {
          entrypoints: [
            { type: "aux_pane", title: "HookPilot" },
            { type: "global", title: "HookPilot" },
          ],
        },
      },
    },
    {
      name: "get_harness_snapshot",
      title: "Get HookPilot Harness Snapshot",
      description:
        "Return the current HookPilot OpenAPI contract inventory, harness components, and live local FastAPI telemetry.",
      inputSchema: {
        type: "object",
        properties: {},
      },
      _meta: {
        ui: {
          visibility: ["model", "app"],
        },
      },
    },
    {
      name: "run_chaos_from_app",
      title: "Run Chaos Simulation (App)",
      description: "Trigger the HookPilot chaotic webhook simulator from the MCP App.",
      inputSchema: {
        type: "object",
        properties: {},
      },
      _meta: {
        ui: {
          visibility: ["app"],
        },
      },
    },
    {
      name: "acknowledge_drift_from_app",
      title: "Acknowledge Drift Alert (App)",
      description: "Acknowledge an open schema drift alert from the MCP App.",
      inputSchema: {
        type: "object",
        properties: {
          alertId: {
            type: "string",
            description: "UUID of the open schema drift alert.",
          },
        },
        required: ["alertId"],
      },
      _meta: {
        ui: {
          visibility: ["app"],
        },
      },
    },
  ],
}));

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  if (name === "open_hookpilot_dashboard" || name === "get_harness_snapshot") {
    const snapshot = await buildSnapshot(repoRoot, apiBaseUrl);
    return {
      content: [{ type: "text", text: summarizeSnapshot(snapshot) }],
      structuredContent: snapshot as unknown as Record<string, unknown>,
    };
  }

  if (name === "run_chaos_from_app") {
    const message = await triggerChaosSimulation(apiBaseUrl);
    const snapshot = await buildSnapshot(repoRoot, apiBaseUrl, message);
    return {
      content: [{ type: "text", text: summarizeSnapshot(snapshot) }],
      structuredContent: snapshot as unknown as Record<string, unknown>,
    };
  }

  if (name === "acknowledge_drift_from_app") {
    const alertId = typeof args?.alertId === "string" ? args.alertId : "";
    if (!alertId) {
      return {
        isError: true,
        content: [{ type: "text", text: "Missing required alertId parameter." }],
      };
    }
    const message = await acknowledgeDriftAlert(apiBaseUrl, alertId);
    const snapshot = await buildSnapshot(repoRoot, apiBaseUrl, message);
    return {
      content: [{ type: "text", text: summarizeSnapshot(snapshot) }],
      structuredContent: snapshot as unknown as Record<string, unknown>,
    };
  }

  return {
    isError: true,
    content: [{ type: "text", text: `Unknown tool: ${name}` }],
  };
});

async function main(): Promise<void> {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err: unknown) => {
  console.error("HookPilot MCP server failed:", err);
  process.exit(1);
});
