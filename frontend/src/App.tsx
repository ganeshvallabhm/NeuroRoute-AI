import { useCallback, useEffect, useState } from "react";
import {
  type ConnectivityResult,
  type HealthResponse,
  type ModelSlotName,
  type ModelsStatusResponse,
  fetchHealth,
  fetchModelsStatus,
  getApiBaseUrl,
  testModelConnectivity,
} from "./lib/api";
import { InferencePlayground } from "./components/InferencePlayground";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [loadingHealth, setLoadingHealth] = useState<boolean>(true);

  const [modelsStatus, setModelsStatus] = useState<ModelsStatusResponse | null>(null);
  const [modelsError, setModelsError] = useState<string | null>(null);

  const [probeResults, setProbeResults] = useState<Record<string, ConnectivityResult>>({});
  const [probingTarget, setProbingTarget] = useState<string | null>(null);
  const [probeError, setProbeError] = useState<string | null>(null);

  const loadBackendState = useCallback(async (signal?: AbortSignal) => {
    setLoadingHealth(true);
    setHealthError(null);
    setModelsError(null);

    try {
      const [healthData, modelsData] = await Promise.all([
        fetchHealth(signal),
        fetchModelsStatus(signal),
      ]);
      setHealth(healthData);
      setModelsStatus(modelsData);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      const message = err instanceof Error ? err.message : "Failed to connect to backend.";
      setHealth(null);
      setHealthError(message);
      setModelsError(message);
    } finally {
      setLoadingHealth(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadBackendState(controller.signal);
    return () => controller.abort();
  }, [loadBackendState]);

  const handleProbe = async (slot?: ModelSlotName) => {
    const key = slot ?? "all";
    setProbingTarget(key);
    setProbeError(null);
    try {
      const response = await testModelConnectivity(slot);
      setProbeResults((prev) => {
        const next = { ...prev };
        for (const item of response.results) {
          next[item.slot] = item;
        }
        return next;
      });
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : "Connectivity probe failed.");
    } finally {
      setProbingTarget(null);
    }
  };

  const apiBaseUrl = getApiBaseUrl();

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 space-y-6">
      <header className="border-b border-slate-800 pb-4">
        <h1 className="text-2xl font-semibold text-white">NeuroRoute AI</h1>
        <p className="text-sm text-slate-400">
          Phase 0 Connectivity Console · Backend target:{" "}
          <code className="text-slate-200">{apiBaseUrl}</code>
        </p>
      </header>

      <section aria-labelledby="health-heading" className="rounded-lg border border-slate-800 bg-slate-900 p-4 space-y-3">
        <div className="flex items-center justify-between gap-4">
          <h2 id="health-heading" className="text-lg font-medium text-white">
            Backend Health Check
          </h2>
          <button
            type="button"
            onClick={() => void loadBackendState()}
            disabled={loadingHealth}
            className="rounded bg-sky-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {loadingHealth ? "Checking..." : "Re-check Health"}
          </button>
        </div>

        {healthError ? (
          <div role="alert" className="rounded border border-red-800 bg-red-950/60 p-3 text-sm text-red-200">
            Backend unreachable: {healthError}
          </div>
        ) : health ? (
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-slate-400">Status</dt>
              <dd className="font-mono text-emerald-400">{health.status.toUpperCase()}</dd>
            </div>
            <div>
              <dt className="text-slate-400">Version</dt>
              <dd className="font-mono text-slate-100">{health.version}</dd>
            </div>
            <div>
              <dt className="text-slate-400">Configured Slots</dt>
              <dd className="font-mono text-slate-100">
                {health.configured_slots} / {health.total_slots}
              </dd>
            </div>
            <div>
              <dt className="text-slate-400">Phase</dt>
              <dd className="text-slate-100">{health.phase}</dd>
            </div>
          </dl>
        ) : (
          <p className="text-sm text-slate-400">Checking backend health...</p>
        )}
      </section>

      <section aria-labelledby="models-heading" className="rounded-lg border border-slate-800 bg-slate-900 p-4 space-y-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h2 id="models-heading" className="text-lg font-medium text-white">
              Provider-Independent Model Slots
            </h2>
            <p className="text-xs text-slate-400">
              Probes configured providers honestly; unconfigured slots are never fabricated.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleProbe()}
            disabled={probingTarget !== null || !health}
            className="rounded bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {probingTarget === "all" ? "Probing All..." : "Test All Connections"}
          </button>
        </div>

        {probeError && (
          <div role="alert" className="rounded border border-red-800 bg-red-950/60 p-3 text-sm text-red-200">
            {probeError}
          </div>
        )}

        {modelsError ? (
          <p className="text-sm text-slate-400">Unavailable until backend is reachable.</p>
        ) : modelsStatus ? (
          <div className="divide-y divide-slate-800">
            {modelsStatus.slots.map((slot) => {
              const probe = probeResults[slot.slot];
              return (
                <div key={slot.slot} className="py-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold text-white">{slot.slot}</span>
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                        {slot.provider}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-xs ${
                          slot.configured
                            ? "bg-emerald-950 text-emerald-300 border border-emerald-800"
                            : "bg-amber-950 text-amber-300 border border-amber-800"
                        }`}
                      >
                        {slot.configured ? "configured" : "unconfigured"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400">
                      Model: <code className="text-slate-200">{slot.model_id}</code> · Base:{" "}
                      <code className="text-slate-300">{slot.base_url}</code>
                    </p>
                    {slot.missing_reason && (
                      <p className="text-xs text-amber-300">{slot.missing_reason}</p>
                    )}
                    {probe && (
                      <p className="text-xs text-slate-300">
                        Probe: <span className="font-mono">{probe.status}</span>
                        {probe.latency_ms !== null ? ` · ${probe.latency_ms} ms` : ""}
                        {probe.response_preview ? ` · "${probe.response_preview}"` : ""}
                        {probe.error ? ` · ${probe.error}` : ""}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => void handleProbe(slot.slot)}
                    disabled={probingTarget !== null}
                    className="self-start sm:self-center rounded border border-slate-700 bg-slate-800 px-3 py-1 text-xs font-medium text-slate-100 hover:bg-slate-700 disabled:opacity-50"
                  >
                    {probingTarget === slot.slot ? "Probing..." : `Probe ${slot.slot}`}
                  </button>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="text-sm text-slate-400">Loading model slots...</p>
        )}
      </section>

      <InferencePlayground />
    </main>
  );
}

export default App;
