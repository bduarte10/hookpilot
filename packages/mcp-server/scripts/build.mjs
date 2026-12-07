import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");
const distDir = path.join(pkgRoot, "dist");

mkdirSync(distDir, { recursive: true });

// 1. Bundle Node MCP stdio server (bundle @hookpilot/api-client; keep MCP SDK external)
await esbuild.build({
  entryPoints: [path.join(pkgRoot, "src/server.ts")],
  bundle: true,
  platform: "node",
  format: "esm",
  target: "node22",
  outfile: path.join(distDir, "server.js"),
  external: ["@modelcontextprotocol/*", "zod"],
  banner: {
    js: "#!/usr/bin/env node",
  },
});

// 2. Bundle browser MCP App client into a single inline JS string
const appBundle = await esbuild.build({
  entryPoints: [path.join(pkgRoot, "src/app/client.ts")],
  bundle: true,
  platform: "browser",
  format: "esm",
  target: "es2022",
  write: false,
  minify: true,
});

const appJs = appBundle.outputFiles[0]?.text ?? "";
if (!appJs) {
  throw new Error("Failed to bundle MCP App client script.");
}

// 3. Emit self-contained single-file HTML for ui://hookpilot/control-plane.html
const html = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>HookPilot Harness & Control Plane</title>
    <style>
      :root {
        color-scheme: light dark;
      }
      * {
        box-sizing: border-box;
      }
      body {
        margin: 0;
        padding: 14px;
        background: var(--color-background-primary, #09090b);
        color: var(--color-text-primary, #f4f4f5);
        font-family: var(--font-sans, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif);
        font-size: 13px;
        line-height: 1.45;
      }
      .stack { display: flex; flex-direction: column; gap: 12px; }
      .row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
      .card {
        background: var(--color-background-secondary, #18181b);
        border: 1px solid var(--color-border-primary, #27272a);
        border-radius: 10px;
        padding: 12px;
      }
      .title { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.01em; }
      .subtitle { margin: 2px 0 0; font-size: 12px; color: var(--color-text-secondary, #a1a1aa); }
      .section-label {
        margin: 0 0 8px;
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--color-text-secondary, #a1a1aa);
      }
      .grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
        gap: 8px;
      }
      .kpi {
        background: var(--color-background-tertiary, #111114);
        border: 1px solid var(--color-border-secondary, #27272a);
        border-radius: 8px;
        padding: 10px;
      }
      .kpi-label { font-size: 11px; color: var(--color-text-secondary, #a1a1aa); }
      .kpi-val {
        margin-top: 4px;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 18px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
      }
      .badge {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
        border: 1px solid var(--color-border-primary, #3f3f46);
        background: var(--color-background-tertiary, #18181b);
      }
      .badge.ok {
        color: var(--color-text-success, #34d399);
        border-color: var(--color-border-success, rgba(52, 211, 153, 0.35));
        background: var(--color-background-success, rgba(16, 185, 129, 0.12));
      }
      .badge.warn {
        color: var(--color-text-warning, #fbbf24);
        border-color: var(--color-border-warning, rgba(251, 191, 36, 0.35));
        background: var(--color-background-warning, rgba(245, 158, 11, 0.12));
      }
      .badge.danger {
        color: var(--color-text-danger, #fb7185);
        border-color: var(--color-border-danger, rgba(251, 113, 133, 0.35));
        background: var(--color-background-danger, rgba(244, 63, 94, 0.12));
      }
      .btn {
        appearance: none;
        border: 1px solid var(--color-border-primary, #3f3f46);
        background: var(--color-background-tertiary, #27272a);
        color: var(--color-text-primary, #f4f4f5);
        border-radius: 7px;
        padding: 6px 10px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
      }
      .btn:hover:not(:disabled) { opacity: 0.9; }
      .btn:disabled { opacity: 0.5; cursor: not-allowed; }
      .btn.primary {
        background: var(--color-background-info, #0284c7);
        border-color: var(--color-border-info, #0ea5e9);
        color: #ffffff;
      }
      .list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
      .item {
        padding: 8px 10px;
        border-radius: 8px;
        border: 1px solid var(--color-border-secondary, #27272a);
        background: var(--color-background-tertiary, #111114);
      }
      .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; }
      .muted { color: var(--color-text-secondary, #a1a1aa); font-size: 11px; }
      .chips { display: flex; flex-wrap: wrap; gap: 6px; }
      .chip {
        padding: 2px 7px;
        border-radius: 6px;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 11px;
        background: var(--color-background-tertiary, #111114);
        border: 1px solid var(--color-border-secondary, #27272a);
      }
    </style>
  </head>
  <body>
    <main id="app" class="stack">
      <div class="card">Loading HookPilot MCP App...</div>
    </main>
    <script type="module">${appJs.replace(/<\/script>/gi, "<\\/script>")}</script>
  </body>
</html>
`;

writeFileSync(path.join(distDir, "control-plane.html"), html, "utf-8");
console.log(
  `Built HookPilot MCP server (${path.join(distDir, "server.js")}) and single-file MCP App (${(Buffer.byteLength(html) / 1024).toFixed(1)} KiB).`,
);
