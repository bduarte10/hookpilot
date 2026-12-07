"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Gauge,
  RotateCcw,
  ShieldAlert,
  Zap,
} from "lucide-react";
import type { TelemetryOverviewResponse } from "@/lib/api";

interface SlaOverviewProps {
  overview: TelemetryOverviewResponse | null;
  busyAction: string | null;
  onResetCircuit: (endpointId: string) => Promise<void>;
  onToggleTargetMode: (endpointId: string, currentUrl: string) => Promise<void>;
}

export function SlaOverview({
  overview,
  busyAction,
  onResetCircuit,
  onToggleTargetMode,
}: SlaOverviewProps) {
  const successRate = overview ? `${overview.success_rate_pct.toFixed(1)}%` : "—";
  const latencyText =
    overview && overview.latency_p50_ms !== null && overview.latency_p95_ms !== null
      ? `${overview.latency_p50_ms.toFixed(1)} / ${overview.latency_p95_ms.toFixed(1)} ms`
      : "—";
  const openDrifts = overview?.open_drift_alerts ?? 0;
  const dlqCount = overview?.dead_letter_count ?? 0;

  return (
    <section aria-label="SLA Telemetry Overview" className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <article className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>Delivery Success Rate</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-zinc-50">
            {successRate}
          </p>
          <p className="mt-1 text-xs text-zinc-500 tabular-nums">
            {overview?.delivered_count ?? 0} delivered · {overview?.total_events ?? 0} total
          </p>
        </article>

        <article className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>Latency (p50 / p95)</span>
            <Gauge className="h-4 w-4 text-sky-400" aria-hidden="true" />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-zinc-50">
            {latencyText}
          </p>
          <p className="mt-1 text-xs text-zinc-500">
            Measured across delivery attempts
          </p>
        </article>

        <article className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>Open Schema Drifts</span>
            <AlertTriangle
              className={`h-4 w-4 ${openDrifts > 0 ? "text-amber-400" : "text-zinc-500"}`}
              aria-hidden="true"
            />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-zinc-50">
            {openDrifts}
          </p>
          <p className="mt-1 text-xs text-zinc-500">
            {openDrifts > 0 ? "Requires review or baseline accept" : "All baselines clean"}
          </p>
        </article>

        <article className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
          <div className="flex items-center justify-between text-xs text-zinc-400">
            <span>Dead Letter Queue</span>
            <ShieldAlert
              className={`h-4 w-4 ${dlqCount > 0 ? "text-rose-400" : "text-zinc-500"}`}
              aria-hidden="true"
            />
          </div>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-zinc-50">
            {dlqCount}
          </p>
          <p className="mt-1 text-xs text-zinc-500 tabular-nums">
            {overview?.open_circuit_breakers ?? 0} open circuit breaker(s)
          </p>
        </article>
      </div>

      {overview && overview.endpoints.length > 0 ? (
        <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/50">
          <div className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Endpoint Health &amp; Circuit Breakers
            </h3>
            <span className="text-xs text-zinc-500">
              {overview.endpoints.length} active integration(s)
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-zinc-800 bg-zinc-950/60 text-zinc-400">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Endpoint</th>
                  <th className="px-4 py-2.5 font-medium">Target</th>
                  <th className="px-4 py-2.5 font-medium">Circuit</th>
                  <th className="px-4 py-2.5 font-medium">Success</th>
                  <th className="px-4 py-2.5 font-medium">p95</th>
                  <th className="px-4 py-2.5 font-medium">Drift / DLQ</th>
                  <th className="px-4 py-2.5 text-right font-medium">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/70">
                {overview.endpoints.map((ep) => {
                  const isFailingSim = ep.target_url.startsWith("sim://fail");
                  return (
                    <tr key={ep.endpoint_id} className="hover:bg-zinc-800/30">
                      <td className="px-4 py-3">
                        <div className="font-medium text-zinc-100">{ep.name}</div>
                        <div className="font-mono text-[11px] text-zinc-500">
                          /ingest/{ep.slug}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-zinc-300">
                        {ep.target_url}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                            ep.circuit_state === "closed"
                              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                              : ep.circuit_state === "half_open"
                                ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
                                : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                          }`}
                        >
                          {ep.circuit_state}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono tabular-nums text-zinc-200">
                        {ep.success_rate_pct.toFixed(0)}%
                      </td>
                      <td className="px-4 py-3 font-mono tabular-nums text-zinc-300">
                        {ep.latency_p95_ms !== null ? `${ep.latency_p95_ms.toFixed(1)} ms` : "—"}
                      </td>
                      <td className="px-4 py-3 font-mono tabular-nums text-zinc-300">
                        <span className={ep.open_drift_alerts > 0 ? "text-amber-300" : ""}>
                          {ep.open_drift_alerts} drift
                        </span>
                        {" · "}
                        <span className={ep.dead_letter_count > 0 ? "text-rose-300" : ""}>
                          {ep.dead_letter_count} dlq
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          {ep.target_url.startsWith("sim://") ? (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() =>
                                void onToggleTargetMode(ep.endpoint_id, ep.target_url)
                              }
                              className="inline-flex items-center gap-1 rounded-md border border-zinc-700 bg-zinc-800 px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-zinc-700 disabled:opacity-50"
                            >
                              <Zap className="h-3 w-3 text-sky-400" aria-hidden="true" />
                              {isFailingSim ? "Set sim://ok" : "Inject 500"}
                            </button>
                          ) : null}
                          {ep.circuit_state !== "closed" ? (
                            <button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => void onResetCircuit(ep.endpoint_id)}
                              className="inline-flex items-center gap-1 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-200 transition hover:bg-amber-500/20 disabled:opacity-50"
                            >
                              <RotateCcw className="h-3 w-3" aria-hidden="true" />
                              Reset Circuit
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </section>
  );
}
