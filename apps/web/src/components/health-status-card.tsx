"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, Database, RefreshCw, ServerOff } from "lucide-react";
import { apiBaseUrl, apiClient, type HealthResponse } from "@/lib/api";

type ProbeState =
  | { kind: "loading" }
  | { kind: "ready"; data: HealthResponse }
  | { kind: "offline"; message: string };

export function HealthStatusCard() {
  const [state, setState] = useState<ProbeState>({ kind: "loading" });
  const [isRefreshing, setIsRefreshing] = useState(false);

  const checkHealth = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const { data, error } = await apiClient.GET("/api/v1/health");
      if (error || !data) {
        setState({
          kind: "offline",
          message: `API unreachable at ${apiBaseUrl}`,
        });
        return;
      }
      setState({ kind: "ready", data });
    } catch {
      setState({
        kind: "offline",
        message: `Waiting for FastAPI server at ${apiBaseUrl}`,
      });
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  const statusBadge = (() => {
    if (state.kind === "loading") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-zinc-700 bg-zinc-800/80 px-2.5 py-0.5 text-xs font-medium text-zinc-300">
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-zinc-400" />
          Checking
        </span>
      );
    }
    if (state.kind === "offline") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-300">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
          API Offline
        </span>
      );
    }
    if (state.data.status === "ok") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
          Healthy
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-300">
        <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
        Degraded
      </span>
    );
  })();

  return (
    <section
      aria-label="Control Plane Health Status"
      className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-zinc-700 bg-zinc-800 text-sky-400">
            <Activity className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-zinc-100">
              Control Plane Runtime
            </h2>
            <p className="text-xs text-zinc-400">
              Typed OpenAPI probe via <code className="text-zinc-300">@hookpilot/api-client</code>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {statusBadge}
          <button
            type="button"
            onClick={() => void checkHealth()}
            disabled={isRefreshing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-zinc-600 hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>
      </div>

      {state.kind === "ready" ? (
        <dl className="mt-5 grid grid-cols-1 gap-4 border-t border-zinc-800 pt-5 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-zinc-400">Service</dt>
            <dd className="mt-1 text-sm font-medium text-zinc-100">
              {state.data.service}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-zinc-400">Version</dt>
            <dd className="mt-1 font-mono text-sm text-zinc-100">
              v{state.data.version}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-zinc-400">Environment</dt>
            <dd className="mt-1 font-mono text-sm text-zinc-100">
              {state.data.environment}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-zinc-400">PostgreSQL</dt>
            <dd className="mt-1 flex items-center gap-1.5 text-sm font-medium">
              <Database
                className={`h-4 w-4 ${
                  state.data.database === "connected"
                    ? "text-emerald-400"
                    : "text-amber-400"
                }`}
                aria-hidden="true"
              />
              <span
                className={
                  state.data.database === "connected"
                    ? "text-emerald-300"
                    : "text-amber-300"
                }
              >
                {state.data.database}
              </span>
            </dd>
          </div>
        </dl>
      ) : state.kind === "offline" ? (
        <div className="mt-5 flex items-center justify-between gap-4 rounded-lg border border-zinc-800 bg-zinc-950/60 px-4 py-3 text-xs text-zinc-300">
          <div className="flex items-center gap-2.5">
            <ServerOff className="h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
            <span>{state.message}</span>
          </div>
          <code className="hidden rounded bg-zinc-900 px-2 py-1 text-zinc-400 sm:inline">
            npm run dev:api
          </code>
        </div>
      ) : (
        <div className="mt-5 border-t border-zinc-800 pt-5 text-xs text-zinc-400">
          Probing <code className="text-zinc-300">/api/v1/health</code>...
        </div>
      )}
    </section>
  );
}
