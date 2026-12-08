"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  Flame,
  Plus,
  Radio,
  RefreshCw,
  Terminal,
  X,
} from "lucide-react";
import {
  apiBaseUrl,
  apiClient,
  type HealthResponse,
  type SchemaDriftAlertRead,
  type SimulationResponse,
  type TelemetryOverviewResponse,
  type WebhookEventDetail,
  type WebhookEventRead,
} from "@/lib/api";
import { DlqPanel } from "@/components/dlq-panel";
import { LiveEventStream } from "@/components/live-event-stream";
import { SchemaDriftPanel } from "@/components/schema-drift-panel";
import { SlaOverview } from "@/components/sla-overview";

type ActiveTab = "stream" | "drift" | "dlq";

export function ControlPlane() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("stream");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [apiOffline, setApiOffline] = useState(false);
  const [sseConnected, setSseConnected] = useState(false);

  const [overview, setOverview] = useState<TelemetryOverviewResponse | null>(null);
  const [events, setEvents] = useState<WebhookEventRead[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<WebhookEventDetail | null>(null);
  const [driftAlerts, setDriftAlerts] = useState<SchemaDriftAlertRead[]>([]);
  const [dlqEvents, setDlqEvents] = useState<WebhookEventRead[]>([]);

  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [lastSimulation, setLastSimulation] = useState<SimulationResponse | null>(null);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [createdSecrets, setCreatedSecrets] = useState<{
    inbound: string;
    outbound: string;
  } | null>(null);
  const [formName, setFormName] = useState("");
  const [formSlug, setFormSlug] = useState("");
  const [formUrl, setFormUrl] = useState("sim://ok");
  const [formError, setFormError] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [healthRes, overviewRes, eventsRes, driftRes, dlqRes] = await Promise.all([
        apiClient.GET("/api/v1/health"),
        apiClient.GET("/api/v1/telemetry/overview"),
        apiClient.GET("/api/v1/events", { params: { query: { limit: 50 } } }),
        apiClient.GET("/api/v1/drift/alerts", { params: { query: { limit: 50 } } }),
        apiClient.GET("/api/v1/dlq", { params: { query: { limit: 50 } } }),
      ]);

      if (!healthRes.data) {
        setApiOffline(true);
        return;
      }

      setApiOffline(false);
      setHealth(healthRes.data);
      if (overviewRes.data) setOverview(overviewRes.data);
      if (eventsRes.data) setEvents(eventsRes.data.items);
      if (driftRes.data) setDriftAlerts(driftRes.data.items);
      if (dlqRes.data) setDlqEvents(dlqRes.data.items);
    } catch {
      setApiOffline(true);
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (typeof EventSource === "undefined") {
      return;
    }
    const source = new EventSource(`${apiBaseUrl}/api/v1/stream/events`);
    const handleRefresh = () => {
      void refreshAll();
    };

    source.addEventListener("connected", () => setSseConnected(true));
    source.addEventListener("event_ingested", handleRefresh);
    source.addEventListener("delivery_updated", handleRefresh);
    source.addEventListener("schema_drift_detected", handleRefresh);
    source.addEventListener("dlq_replayed", handleRefresh);
    source.onerror = () => setSseConnected(false);

    return () => {
      source.close();
      setSseConnected(false);
    };
  }, [refreshAll]);

  const handleSelectEvent = useCallback(async (eventId: string) => {
    const res = await apiClient.GET("/api/v1/events/{event_id}", {
      params: { path: { event_id: eventId } },
    });
    if (res.data) {
      setSelectedEvent(res.data);
    }
  }, []);

  const handleRunChaos = async () => {
    setBusyAction("chaos");
    try {
      const res = await apiClient.POST("/api/v1/simulator/run", {
        body: {
          scenarios: [
            "valid",
            "duplicate",
            "bad_signature",
            "stale_timestamp",
            "schema_mutated",
          ],
          process_immediately: true,
        },
      });
      if (res.data) {
        setLastSimulation(res.data);
      }
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleAcknowledgeDrift = async (alertId: string) => {
    setBusyAction(alertId);
    try {
      await apiClient.POST("/api/v1/drift/alerts/{alert_id}/acknowledge", {
        params: { path: { alert_id: alertId } },
      });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleAcceptBaseline = async (alertId: string) => {
    setBusyAction(alertId);
    try {
      await apiClient.POST("/api/v1/drift/alerts/{alert_id}/accept-baseline", {
        params: { path: { alert_id: alertId } },
      });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleReplaySingle = async (eventId: string) => {
    setBusyAction(eventId);
    try {
      await apiClient.POST("/api/v1/dlq/{event_id}/replay", {
        params: { path: { event_id: eventId } },
        body: { reset_circuit: true },
      });
      await apiClient.POST("/api/v1/deliveries/process", { body: { limit: 50 } });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleReplayAll = async () => {
    setBusyAction("replay-all");
    try {
      await apiClient.POST("/api/v1/dlq/replay", {
        body: { limit: 50, reset_circuit: true },
      });
      await apiClient.POST("/api/v1/deliveries/process", { body: { limit: 50 } });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleResetCircuit = async (endpointId: string) => {
    setBusyAction(endpointId);
    try {
      await apiClient.POST("/api/v1/endpoints/{endpoint_id}/reset-circuit", {
        params: { path: { endpoint_id: endpointId } },
      });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleToggleTargetMode = async (endpointId: string, currentUrl: string) => {
    setBusyAction(endpointId);
    try {
      const nextUrl = currentUrl.startsWith("sim://fail") ? "sim://ok" : "sim://fail-500";
      await apiClient.PATCH("/api/v1/endpoints/{endpoint_id}", {
        params: { path: { endpoint_id: endpointId } },
        body: { target_url: nextUrl },
      });
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const handleCreateEndpoint = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setBusyAction("create-endpoint");
    try {
      const res = await apiClient.POST("/api/v1/endpoints", {
        body: {
          name: formName.trim(),
          slug: formSlug.trim().toLowerCase(),
          target_url: formUrl.trim(),
          max_retries: 5,
          circuit_failure_threshold: 5,
          circuit_recovery_seconds: 60,
        },
      });
      if (res.error || !res.data) {
        setFormError("Could not create endpoint. Check slug format and uniqueness.");
        return;
      }
      setCreatedSecrets({
        inbound: res.data.signing_secret,
        outbound: res.data.outbound_secret,
      });
      setFormName("");
      setFormSlug("");
      setFormUrl("sim://ok");
      setShowCreateForm(false);
      await refreshAll();
    } finally {
      setBusyAction(null);
    }
  };

  const openDriftCount = driftAlerts.filter((a) => a.status === "open").length;

  return (
    <div className="space-y-8">
      <header className="flex flex-col gap-4 border-b border-zinc-800 pb-6 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="mb-2.5 flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-xs font-medium text-sky-300">
              <Terminal className="h-3.5 w-3.5" aria-hidden="true" />
              HookPilot Control Plane
            </span>
            {apiOffline ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-300">
                API Offline
              </span>
            ) : health ? (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                  health.status === "ok"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-300"
                }`}
              >
                <Activity className="h-3 w-3" aria-hidden="true" />
                {health.status === "ok" ? "Healthy" : "Degraded"} · DB {health.database}
              </span>
            ) : null}
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                sseConnected
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-zinc-700 bg-zinc-900 text-zinc-400"
              }`}
            >
              <Radio className="h-3 w-3" aria-hidden="true" />
              {sseConnected ? "SSE Live" : "SSE Standby"}
            </span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-zinc-50 sm:text-3xl">
            Customer Integration &amp; Webhook Workbench
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Real-time HMAC ingestion, schema drift detection, circuit breakers, and one-click DLQ
            replay.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={busyAction !== null || apiOffline}
            onClick={() => void handleRunChaos()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Flame className="h-3.5 w-3.5" aria-hidden="true" />
            {busyAction === "chaos" ? "Simulating..." : "Run Chaos Simulation"}
          </button>

          <button
            type="button"
            onClick={() => setShowCreateForm((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-zinc-800"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            New Endpoint
          </button>

          <button
            type="button"
            onClick={() => void refreshAll()}
            aria-label="Refresh Control Plane"
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-xs font-medium text-zinc-200 transition hover:bg-zinc-800"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </header>

      {createdSecrets ? (
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
          <div className="space-y-1.5">
            <p>
              <strong>Endpoint created.</strong> Copy both one-time HMAC secrets now.
            </p>
            <p>
              Secret for the producer (inbound):{" "}
              <code className="break-all rounded bg-zinc-950 px-2 py-0.5 font-mono text-emerald-300">
                {createdSecrets.inbound}
              </code>
            </p>
            <p>
              Secret for the destination (outbound):{" "}
              <code className="break-all rounded bg-zinc-950 px-2 py-0.5 font-mono text-emerald-300">
                {createdSecrets.outbound}
              </code>
            </p>
          </div>
          <button
            type="button"
            onClick={() => setCreatedSecrets(null)}
            aria-label="Dismiss signing secrets banner"
            className="text-emerald-300 hover:text-emerald-100"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {lastSimulation ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-500/30 bg-sky-500/10 px-4 py-3 text-xs text-sky-100">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <strong>Chaos Simulation ({lastSimulation.endpoint_slug}):</strong>
            <span>
              {lastSimulation.outcomes.filter((o) => o.accepted).length} accepted /{" "}
              {lastSimulation.outcomes.filter((o) => o.deduplicated).length} deduplicated /{" "}
              {lastSimulation.outcomes.filter((o) => !o.accepted).length} rejected (401)
            </span>
            {lastSimulation.delivery_summary ? (
              <span className="font-mono text-sky-300">
                delivered={lastSimulation.delivery_summary.delivered} retrying=
                {lastSimulation.delivery_summary.retrying} dlq=
                {lastSimulation.delivery_summary.dead_lettered}
              </span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={() => setLastSimulation(null)}
            aria-label="Dismiss simulation report"
            className="text-sky-300 hover:text-sky-100"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {showCreateForm ? (
        <form
          onSubmit={(e) => void handleCreateEndpoint(e)}
          className="grid grid-cols-1 gap-4 rounded-xl border border-zinc-800 bg-zinc-900/70 p-5 sm:grid-cols-4"
        >
          <div>
            <label htmlFor="ep-name" className="block text-xs font-medium text-zinc-300">
              Name
            </label>
            <input
              id="ep-name"
              required
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              placeholder="Acme Billing"
              className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 text-xs text-zinc-100"
            />
          </div>
          <div>
            <label htmlFor="ep-slug" className="block text-xs font-medium text-zinc-300">
              Slug
            </label>
            <input
              id="ep-slug"
              required
              pattern="^[a-z0-9][a-z0-9-]*$"
              value={formSlug}
              onChange={(e) => setFormSlug(e.target.value)}
              placeholder="acme-billing"
              className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 font-mono text-xs text-zinc-100"
            />
          </div>
          <div>
            <label htmlFor="ep-url" className="block text-xs font-medium text-zinc-300">
              Target URL
            </label>
            <input
              id="ep-url"
              required
              value={formUrl}
              onChange={(e) => setFormUrl(e.target.value)}
              placeholder="sim://ok"
              className="mt-1 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 font-mono text-xs text-zinc-100"
            />
          </div>
          <div className="flex items-end gap-2">
            <button
              type="submit"
              disabled={busyAction !== null}
              className="w-full rounded-lg bg-zinc-100 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-white disabled:opacity-50"
            >
              Create
            </button>
          </div>
          {formError ? (
            <p className="text-xs text-rose-400 sm:col-span-4">{formError}</p>
          ) : null}
        </form>
      ) : null}

      <SlaOverview
        overview={overview}
        busyAction={busyAction}
        onResetCircuit={handleResetCircuit}
        onToggleTargetMode={handleToggleTargetMode}
      />

      <div className="space-y-4">
        <div
          role="tablist"
          aria-label="Control Plane Views"
          className="flex flex-wrap gap-2 border-b border-zinc-800 pb-3"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "stream"}
            onClick={() => setActiveTab("stream")}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
              activeTab === "stream"
                ? "bg-zinc-100 text-zinc-950"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
            }`}
          >
            Live Event Stream ({events.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "drift"}
            onClick={() => setActiveTab("drift")}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
              activeTab === "drift"
                ? "bg-zinc-100 text-zinc-950"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
            }`}
          >
            Schema Drift ({openDriftCount} open)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "dlq"}
            onClick={() => setActiveTab("dlq")}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-medium transition ${
              activeTab === "dlq"
                ? "bg-zinc-100 text-zinc-950"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"
            }`}
          >
            Dead Letter Queue ({dlqEvents.length})
          </button>
        </div>

        {activeTab === "stream" ? (
          <LiveEventStream
            events={events}
            selectedEvent={selectedEvent}
            sseConnected={sseConnected}
            onSelectEvent={handleSelectEvent}
          />
        ) : activeTab === "drift" ? (
          <SchemaDriftPanel
            alerts={driftAlerts}
            busyAction={busyAction}
            onAcknowledge={handleAcknowledgeDrift}
            onAcceptBaseline={handleAcceptBaseline}
          />
        ) : (
          <DlqPanel
            events={dlqEvents}
            busyAction={busyAction}
            onReplaySingle={handleReplaySingle}
            onReplayAll={handleReplayAll}
          />
        )}
      </div>
    </div>
  );
}
