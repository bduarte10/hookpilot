"use client";

import { AlertTriangle, Check, CheckCircle2, GitCompare } from "lucide-react";
import type { SchemaDriftAlertRead } from "@/lib/api";

interface SchemaDriftPanelProps {
  alerts: SchemaDriftAlertRead[];
  busyAction: string | null;
  onAcknowledge: (alertId: string) => Promise<void>;
  onAcceptBaseline: (alertId: string) => Promise<void>;
}

export function SchemaDriftPanel({
  alerts,
  busyAction,
  onAcknowledge,
  onAcceptBaseline,
}: SchemaDriftPanelProps) {
  if (alerts.length === 0) {
    return (
      <section
        aria-label="Schema Drift Alerts"
        className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-8 text-center"
      >
        <CheckCircle2 className="mx-auto h-7 w-7 text-emerald-400" aria-hidden="true" />
        <h3 className="mt-3 text-sm font-semibold text-zinc-100">No schema drift detected</h3>
        <p className="mt-1 text-xs text-zinc-400">
          Every inbound payload matches its inferred JSON Schema baseline. Run the Chaos Simulator
          to test a breaking field mutation.
        </p>
      </section>
    );
  }

  return (
    <section aria-label="Schema Drift Alerts" className="space-y-4">
      {alerts.map((alert) => {
        const isOpen = alert.status === "open";
        return (
          <article
            key={alert.id}
            className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div
                  className={`mt-0.5 flex h-8 w-8 items-center justify-center rounded-lg border ${
                    alert.severity === "breaking"
                      ? "border-rose-500/30 bg-rose-500/10 text-rose-400"
                      : "border-amber-500/30 bg-amber-500/10 text-amber-400"
                  }`}
                >
                  <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-mono text-sm font-semibold text-zinc-100">
                      {alert.event_type}
                    </h3>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        alert.severity === "breaking"
                          ? "bg-rose-500/15 text-rose-300"
                          : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {alert.severity}
                    </span>
                    <span className="rounded-full border border-zinc-700 bg-zinc-800 px-2 py-0.5 text-[10px] font-medium uppercase text-zinc-300">
                      {alert.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-zinc-400">
                    {alert.diffs.length} structural field diff(s) detected against baseline
                  </p>
                </div>
              </div>

              {isOpen ? (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => void onAcknowledge(alert.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:bg-zinc-700 disabled:opacity-50"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    Acknowledge
                  </button>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => void onAcceptBaseline(alert.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25 disabled:opacity-50"
                  >
                    <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                    Accept as Baseline
                  </button>
                </div>
              ) : null}
            </div>

            <div className="mt-4 overflow-x-auto rounded-lg border border-zinc-800 bg-zinc-950/70">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-800 text-zinc-400">
                  <tr>
                    <th className="px-3 py-2 font-medium">Field Path</th>
                    <th className="px-3 py-2 font-medium">Change</th>
                    <th className="px-3 py-2 font-medium">Expected</th>
                    <th className="px-3 py-2 font-medium">Actual</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/70 font-mono text-[11px]">
                  {alert.diffs.map((diff) => (
                    <tr key={`${diff.path}-${diff.change_type}`}>
                      <td className="px-3 py-2 text-zinc-100">{diff.path}</td>
                      <td className="px-3 py-2">
                        <span
                          className={
                            diff.change_type === "added" ? "text-amber-300" : "text-rose-300"
                          }
                        >
                          {diff.change_type}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-zinc-400">{diff.expected_type ?? "—"}</td>
                      <td className="px-3 py-2 text-sky-300">{diff.actual_type ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
        );
      })}
    </section>
  );
}
