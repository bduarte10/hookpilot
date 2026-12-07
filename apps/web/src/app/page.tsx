import {
  AlertTriangle,
  BarChart3,
  RotateCcw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { HealthStatusCard } from "@/components/health-status-card";

const modules = [
  {
    name: "Webhook Ingestion & HMAC",
    phase: "Phase 1 Ready",
    status: "Ready",
    description:
      "Constant-time HMAC signature checks, anti-replay timestamp windows, and PostgreSQL-backed idempotency keys.",
    icon: ShieldCheck,
  },
  {
    name: "Schema Drift Detector",
    phase: "Phase 2",
    status: "Planned",
    description:
      "Python JSON Schema inference and structural payload diff alerts whenever a customer integration mutates fields.",
    icon: AlertTriangle,
  },
  {
    name: "DLQ & One-Click Replay",
    phase: "Phase 1 API Ready",
    status: "Ready",
    description:
      "Exponential backoff with jitter, per-endpoint circuit breakers, and safe single or batch dead-letter replay.",
    icon: RotateCcw,
  },
  {
    name: "SLA Telemetry & Stream",
    phase: "Phase 2",
    status: "Planned",
    description:
      "Real-time SSE event stream, p50/p95 delivery latency tracking, and integration health scorecards.",
    icon: BarChart3,
  },
] as const;

export default function HomePage() {
  return (
    <main className="mx-auto max-w-5xl px-6 py-12">
      <header className="mb-10 flex flex-col gap-4 border-b border-zinc-800 pb-8 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
            <Terminal className="h-3.5 w-3.5" aria-hidden="true" />
            Phase 1 · FDE Backend Core Active
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-zinc-50">
            HookPilot Control Plane
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-zinc-400">
            Customer integration &amp; webhook reliability workbench built end-to-end with
            Next.js, FastAPI, PostgreSQL, and an Antigravity zero-drift agentic harness.
          </p>
        </div>
      </header>

      <div className="space-y-8">
        <HealthStatusCard />

        <section aria-label="Control Plane Modules">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
              Upcoming Control Plane Capabilities
            </h2>
            <span className="text-xs text-zinc-500">Spec-driven delivery · Phases 1–3</span>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {modules.map((mod) => {
              const Icon = mod.icon;
              return (
                <article
                  key={mod.name}
                  className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 transition hover:border-zinc-700"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <Icon className="h-4 w-4 text-sky-400" aria-hidden="true" />
                      <h3 className="text-sm font-semibold text-zinc-100">
                        {mod.name}
                      </h3>
                    </div>
                    <span
                      className={`rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                        mod.status === "Ready"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                          : "border-zinc-800 bg-zinc-950 text-zinc-400"
                      }`}
                    >
                      {mod.phase}
                    </span>
                  </div>
                  <p className="mt-2.5 text-xs leading-relaxed text-zinc-400">
                    {mod.description}
                  </p>
                </article>
              );
            })}
          </div>
        </section>
      </div>
    </main>
  );
}
