import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(pkgRoot, "..", "..");
const serverEntry = path.join(pkgRoot, "dist", "server.js");

const transport = new StdioClientTransport({
  command: process.execPath,
  args: [serverEntry],
  env: {
    ...process.env,
    HOOKPILOT_REPO_ROOT: repoRoot,
    HOOKPILOT_API_URL: "http://127.0.0.1:1",
  },
});

const client = new Client({ name: "hookpilot-smoke-test", version: "0.1.0" });

try {
  await client.connect(transport);

  const tools = await client.listTools();
  const toolNames = tools.tools.map((t) => t.name);
  assert.ok(toolNames.includes("open_hookpilot_dashboard"), "Missing open_hookpilot_dashboard tool");
  assert.ok(toolNames.includes("get_harness_snapshot"), "Missing get_harness_snapshot tool");
  assert.ok(toolNames.includes("run_chaos_from_app"), "Missing run_chaos_from_app tool");

  const dashboardTool = tools.tools.find((t) => t.name === "open_hookpilot_dashboard");
  const meta = dashboardTool?._meta;
  assert.equal(
    meta?.ui?.resourceUri,
    "ui://hookpilot/control-plane.html",
    "open_hookpilot_dashboard must declare ui://hookpilot/control-plane.html",
  );

  const resources = await client.listResources();
  const appResource = resources.resources.find((r) => r.uri === "ui://hookpilot/control-plane.html");
  assert.ok(appResource, "Missing ui://hookpilot/control-plane.html resource");
  assert.equal(appResource.mimeType, "text/html;profile=mcp-app");

  const readRes = await client.readResource({ uri: "ui://hookpilot/control-plane.html" });
  const firstContent = readRes.contents[0];
  assert.ok(firstContent && "text" in firstContent && firstContent.text.length > 500);
  assert.ok(firstContent.text.includes("HookPilot Harness"), "Bundled HTML missing app shell");

  const callRes = await client.callTool({ name: "open_hookpilot_dashboard", arguments: {} });
  const sc = callRes.structuredContent;
  assert.ok(sc && typeof sc === "object", "open_hookpilot_dashboard must return structuredContent");
  assert.equal(sc.contract.openapiExists, true);
  assert.ok(Number(sc.contract.operationCount) >= 15, "Expected >= 15 OpenAPI operations");

  console.log(
    `MCP smoke test passed: ${toolNames.length} tools, 1 MCP App resource (${(firstContent.text.length / 1024).toFixed(1)} KiB), ${sc.contract.operationCount} OpenAPI ops.`,
  );
} finally {
  await client.close();
}
