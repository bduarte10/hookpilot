"use client";

import { useState } from "react";
import { ChevronRight, Clock, Code2, Radio } from "lucide-react";
import type { WebhookEventDetail, WebhookEventRead } from "@/lib/api";

interface LiveEventStreamProps {
  events: WebhookEventRead[];
  selectedEvent: WebhookEventDetail | null;
  sseConnected: boolean;
  onSelectEvent: (eventId: string) => Promise<void>;
}

const STATUS_FILTERS = ["all", "delivered", "pending", "retrying", "dead_letter"] as const;

export function LiveEventStream({
  events,
  selectedEvent,
  sseConnected,
  onSelectEvent,
}: LiveEventStreamProps) {
  const [statusFilter, setStatusFilter] = useState<(typeof STATUS_FILTERS)[number]>("all");

  const filtered =
    statusFilter === "all" ? events : events.filter((ev) => ev.status === statusFilter);

  return (
    <section aria-label="Live Webhook Event Stream" className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/50 lg:col-span-7">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800 px-4 py-3">
          <div className="flex items-center gap-2">
            <Radio
              className={`h-4 w-4 ${sseConnected ? "text-emerald-400" : "text-zinc-500"}`}
              aria-hidden="true"
            />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
              Live Event Stream
            </h3>
            <span className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-[11px] text-zinc-400">
              {filtered.length}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter events by status">
            {STATUS_FILTERS.map((filter) => (
              <button
                key={filter}
                type="button"
                onClick={() => setStatusFilter(filter)}
                className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                  statusFilter === filter
                    ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                    : "text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
                }`}
              >
                {filter}
              </button>
            ))}
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="p-8 text-center text-xs text-zinc-400">
            No webhook events match this filter yet. Click{" "}
            <strong className="text-zinc-200">Run Chaos Simulation</strong> above to generate live traffic.
          </div>
        ) : (
          <ul className="divide-y divide-zinc-800/70">
            {filtered.map((ev) => {
              const isSelected = selectedEvent?.id === ev.id;
              return (
                <li key={ev.id}>
                  <button
                    type="button"
                    onClick={() => void onSelectEvent(ev.id)}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition ${
                      isSelected ? "bg-sky-500/10" : "hover:bg-zinc-800/40"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            ev.status === "delivered"
                              ? "bg-emerald-500/15 text-emerald-300"
                              : ev.status === "dead_letter"
                                ? "bg-rose-500/15 text-rose-300"
                                : "bg-amber-500/15 text-amber-300"
                          }`}
                        >
                          {ev.status}
                        </span>
                        <span className="truncate font-mono text-xs font-medium text-zinc-100">
                          {ev.event_type}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center gap-2 text-[11px] text-zinc-500">
                        <span className="truncate font-mono">{ev.idempotency_key}</span>
                        <span>·</span>
                        <span className="tabular-nums">{ev.attempt_count} attempt(s)</span>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 text-[11px] text-zinc-400">
                      {ev.last_status_code ? (
                        <span className="font-mono">{ev.last_status_code}</span>
                      ) : null}
                      <ChevronRight className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 lg:col-span-5">
        <div className="mb-3 flex items-center gap-2 border-b border-zinc-800 pb-3">
          <Code2 className="h-4 w-4 text-sky-400" aria-hidden="true" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
            Event Inspector
          </h3>
        </div>

        {!selectedEvent ? (
          <p className="py-10 text-center text-xs text-zinc-500">
            Select an event from the stream to inspect its JSON payload and delivery attempts.
          </p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-xs">
              <div>
                <span className="text-[11px] text-zinc-500">Event Type</span>
                <p className="font-mono text-zinc-100">{selectedEvent.event_type}</p>
              </div>
              <div>
                <span className="text-[11px] text-zinc-500">Status</span>
                <p className="font-mono text-zinc-100">{selectedEvent.status}</p>
              </div>
              <div className="col-span-2">
                <span className="text-[11px] text-zinc-500">Idempotency Key</span>
                <p className="truncate font-mono text-zinc-300">
                  {selectedEvent.idempotency_key}
                </p>
              </div>
            </div>

            <div>
              <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                Payload JSON
              </h4>
              <pre className="max-h-52 overflow-auto rounded-lg border border-zinc-800 bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-sky-200">
                {JSON.stringify(selectedEvent.payload, null, 2)}
              </pre>
            </div>

            <div>
              <h4 className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Delivery Attempts ({selectedEvent.attempts.length})
              </h4>
              {selectedEvent.attempts.length === 0 ? (
                <p className="text-xs text-zinc-500">No delivery attempts recorded yet.</p>
              ) : (
                <ul className="space-y-2">
                  {selectedEvent.attempts.map((att) => (
                    <li
                      key={att.id}
                      className="rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-zinc-200">
                          #{att.attempt_number} · {att.outcome}
                        </span>
                        <span className="font-mono tabular-nums text-zinc-400">
                          {att.http_status ?? "—"} · {att.latency_ms.toFixed(1)} ms
                        </span>
                      </div>
                      {att.error_message ? (
                        <p className="mt-1 text-[11px] text-rose-300">{att.error_message}</p>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
