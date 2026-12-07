"use client";

import { CheckCircle2, RotateCcw } from "lucide-react";
import type { WebhookEventRead } from "@/lib/api";

interface DlqPanelProps {
  events: WebhookEventRead[];
  busyAction: string | null;
  onReplaySingle: (eventId: string) => Promise<void>;
  onReplayAll: () => Promise<void>;
}

export function DlqPanel({
  events,
  busyAction,
  onReplaySingle,
  onReplayAll,
}: DlqPanelProps) {
  if (events.length === 0) {
    return (
      <section
        aria-label="Dead Letter Queue"
        className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-8 text-center"
      >
        <CheckCircle2 className="mx-auto h-7 w-7 text-emerald-400" aria-hidden="true" />
        <h3 className="mt-3 text-sm font-semibold text-zinc-100">Dead Letter Queue is empty</h3>
        <p className="mt-1 text-xs text-zinc-400">
          Events only land here after exhausting all exponential-backoff retry attempts.
        </p>
      </section>
    );
  }

  return (
    <section
      aria-label="Dead Letter Queue"
      className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/50"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800 px-4 py-3">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
            Dead Letter Queue ({events.length})
          </h3>
          <p className="text-[11px] text-zinc-400">
            Human-in-the-Loop replay resets attempt counters and re-queues events for delivery.
          </p>
        </div>

        <button
          type="button"
          disabled={busyAction !== null}
          onClick={() => void onReplayAll()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25 disabled:opacity-50"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          Replay All &amp; Process
        </button>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-800 bg-zinc-950/60 text-zinc-400">
            <tr>
              <th className="px-4 py-2.5 font-medium">Event</th>
              <th className="px-4 py-2.5 font-medium">Attempts</th>
              <th className="px-4 py-2.5 font-medium">Last Error</th>
              <th className="px-4 py-2.5 text-right font-medium">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/70">
            {events.map((ev) => (
              <tr key={ev.id} className="hover:bg-zinc-800/30">
                <td className="px-4 py-3">
                  <div className="font-mono font-medium text-zinc-100">{ev.event_type}</div>
                  <div className="font-mono text-[11px] text-zinc-500">{ev.idempotency_key}</div>
                </td>
                <td className="px-4 py-3 font-mono tabular-nums text-zinc-300">
                  {ev.attempt_count} ({ev.last_status_code ?? "err"})
                </td>
                <td className="px-4 py-3 text-rose-300">{ev.last_error ?? "Delivery failed"}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => void onReplaySingle(ev.id)}
                    className="inline-flex items-center gap-1 rounded-md border border-zinc-700 bg-zinc-800 px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-zinc-700 disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" aria-hidden="true" />
                    Replay
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
