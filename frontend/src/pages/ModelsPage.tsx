import { useEffect, useRef, useState, type ReactElement } from "react";
import { Boxes, CircleAlert } from "lucide-react";
import {
  fetchComponents,
  fetchModelsStatus,
  fetchRoutingPolicy,
  isRequestAbortError,
  isRequestTimeoutError,
  simulateOptimizerEvaluation,
  testModelConnectivity,
  type ComponentsResponse,
  type ConnectivityResult,
  type ModelsStatusResponse,
  type ModelSlotName,
  type OptimizerEvaluationResponse,
  type RoutingPolicyResponse,
} from "../lib/api";
import { InlineNotice, MetricTile, PageIntro, Panel, StatePill } from "../components/ui";

export function ModelsPage(): ReactElement {
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [components, setComponents] = useState<ComponentsResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [probeMessage, setProbeMessage] = useState<string | null>(null);
  const [probeResults, setProbeResults] = useState<Partial<Record<ModelSlotName, ConnectivityResult>>>({});
  const [probing, setProbing] = useState(false);
  const [simulation, setSimulation] = useState<OptimizerEvaluationResponse | null>(null);
  const [simulating, setSimulating] = useState(false);
  const probeController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchModelsStatus(controller.signal),
      fetchComponents(controller.signal),
      fetchRoutingPolicy(controller.signal),
    ])
      .then(([modelStatus, componentStatus, routingPolicy]) => {
        if (controller.signal.aborted) return;
        setModels(modelStatus);
        setComponents(componentStatus);
        setPolicy(routingPolicy);
        setError(null);
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Model registry unavailable.");
        }
      });

    return () => {
      controller.abort();
      probeController.current?.abort();
    };
  }, []);

  const probe = async (slot?: ModelSlotName) => {
    probeController.current?.abort();
    probeController.current = new AbortController();
    setProbing(true);
    setProbeMessage("Running live provider probe…");
    try {
      const response = await testModelConnectivity(slot, "Reply with OK.", probeController.current.signal);
      setProbeResults((current) => {
        const next = { ...current };
        for (const item of response.results) {
          next[item.slot] = item;
        }
        return next;
      });
      setProbeMessage(`${response.results.length} slot probe(s) completed; ${response.connected_count} reachable.`);
    } catch (err) {
      if (isRequestAbortError(err)) return;
      if (isRequestTimeoutError(err)) {
        setProbeMessage("Connectivity probe timed out.");
      } else {
        setProbeMessage(err instanceof Error ? err.message : "Connectivity probe failed.");
      }
    } finally {
      setProbing(false);
    }
  };

  const distinctModelCount = new Set(
    (models?.slots ?? []).filter((s) => s.configured).map((s) => `${s.provider}:${s.model_id}`),
  ).size;

  const advSlot = models?.slots.find((s) => s.slot === "advanced");
  const verSlot = models?.slots.find((s) => s.slot === "verifier");
  const sharedVerifierFamily =
    advSlot && verSlot && advSlot.provider === verSlot.provider && advSlot.model_id === verSlot.model_id;

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="CAPABILITY REGISTRY · SLOTS & ALLOWLIST"
        title="Model Registry"
        description="Inspect the four logical model slots, distinct configured model IDs, and allowlisted computational components."
        action={(
          <button className="btn-secondary" type="button" disabled={probing} onClick={() => void probe()}>
            {probing ? "Testing…" : "Test all connections (uses quota)"}
          </button>
        )}
      />

      {error ? <InlineNotice tone="danger" role="alert">{error}</InlineNotice> : null}
      {probeMessage ? <InlineNotice tone="info">{probeMessage}</InlineNotice> : null}

      <div className="metric-grid">
        <MetricTile
          label="Logical model slots"
          value={models ? String(models.total_count) : "4"}
          detail="lightweight · advanced · vision · verifier"
          tone="teal"
        />
        <MetricTile
          label="Distinct configured models"
          value={models ? String(distinctModelCount) : "—"}
          detail="Unique provider/model IDs active in .env"
          tone="indigo"
        />
        <MetricTile
          label="Allowlisted components"
          value={components ? String(components.total_count) : "—"}
          detail="Registered tools, estimators & models"
          tone="teal"
        />
        <MetricTile
          label="Optimizer threshold"
          value={`${policy?.min_sample_threshold ?? 5} samples`}
          detail="Minimum labeled feedback before adapting"
          tone="amber"
        />
      </div>

      <InlineNotice tone="warning">
        <div style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
          <strong>Logical slots vs underlying models (configured ≠ live-tested):</strong>
          <span>
            NeuroRoute defines four architectural roles (<code>lightweight</code>, <code>advanced</code>, <code>vision</code>,{" "}
            <code>verifier</code>) so different providers can be swapped independently. A &ldquo;Configured&rdquo; badge means credentials exist
            in server environment settings—it does not guarantee live reachability until a manual probe runs (which consumes quota).
            {sharedVerifierFamily
              ? ` Currently, both advanced and verifier slots resolve to ${advSlot.model_id}, so verifier checks share the same model family rather than independent cross-model verification.`
              : " Verifier independence depends on whether advanced and verifier point to distinct model families."}
          </span>
        </div>
      </InlineNotice>

      <div className="balanced-grid">
        {(models?.slots ?? []).map((slot) => {
          const tested = probeResults[slot.slot];
          return (
            <Panel key={slot.slot} title={`${slot.slot.toUpperCase()} slot`} subtitle={`${slot.provider} · ${slot.base_url}`}>
              <div className="stack-md">
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", flexWrap: "wrap" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                    <Boxes aria-hidden="true" style={{ width: 18, height: 18, color: "var(--accent-primary)" }} />
                    <code style={{ fontSize: "14px", fontWeight: 600 }}>{slot.model_id}</code>
                  </div>
                  <span className={`badge-tag ${slot.configured ? "badge-tag--teal" : "badge-tag--amber"}`}>
                    {slot.configured ? "Configured (untested)" : "Unconfigured"}
                  </span>
                </div>

                {slot.missing_reason ? (
                  <p style={{ margin: 0, fontSize: "13px", color: "var(--status-warning)" }}>
                    <CircleAlert aria-hidden="true" style={{ width: 14, height: 14, verticalAlign: "middle", marginRight: "6px" }} />
                    {slot.missing_reason}
                  </p>
                ) : null}

                {tested ? (
                  <div
                    style={{
                      padding: "10px 12px",
                      borderRadius: "6px",
                      border: "1px solid var(--border-subtle)",
                      background: "var(--bg-elevated)",
                      fontSize: "13px",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "8px", marginBottom: "4px" }}>
                      <strong>Last live probe:</strong>
                      <StatePill state={tested.reachable ? "completed" : "failed"} />
                    </div>
                    <span>
                      {tested.reachable
                        ? `Reachable (${tested.latency_ms ?? "?"} ms) — preview: "${tested.response_preview ?? ""}"`
                        : tested.error ?? tested.status}
                    </span>
                  </div>
                ) : null}

                <button
                  className="btn-secondary btn-sm"
                  type="button"
                  disabled={probing || !slot.configured}
                  onClick={() => void probe(slot.slot)}
                >
                  Test connection (live API call)
                </button>
              </div>
            </Panel>
          );
        })}
      </div>

      <Panel
        title="Allowlisted computational components"
        subtitle={`${components?.total_count ?? 0} registered components permitted during DAG planning and execution`}
      >
        {components?.components.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Component ID</th>
                  <th>Name & Category</th>
                  <th>Execution Type</th>
                  <th>Capabilities</th>
                  <th>Timeout</th>
                </tr>
              </thead>
              <tbody>
                {components.components.map((component) => (
                  <tr key={component.component_id}>
                    <td>
                      <code>{component.component_id}</code>
                    </td>
                    <td>
                      <strong>{component.name}</strong>
                      <small>{component.category}</small>
                    </td>
                    <td>
                      <span className={`badge-tag ${component.uses_llm ? "badge-tag--indigo" : "badge-tag--teal"}`}>
                        {component.uses_llm ? "External LLM" : "Local deterministic"}
                      </span>
                    </td>
                    <td>{component.capabilities.join(", ")}</td>
                    <td className="mono">{component.timeout_seconds}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No component metadata loaded</h3>
            <p>Confirm the backend is running to inspect allowlisted components.</p>
          </div>
        )}
      </Panel>

      <Panel
        title="Routing Intelligence & policy statistics"
        subtitle={`Min samples: ${policy?.min_sample_threshold ?? 5} · Stability margin: ${policy?.switch_margin_threshold ?? 0.08} · Correctness floor: ${policy?.correctness_floor ?? 0.55}`}
        action={
          <button
            className="btn-secondary btn-sm"
            type="button"
            disabled={simulating}
            onClick={() => {
              setSimulating(true);
              simulateOptimizerEvaluation()
                .then((res) => {
                  setSimulation(res);
                  setError(null);
                })
                .catch((err) => {
                  if (!isRequestAbortError(err)) {
                    setError(err instanceof Error ? err.message : "Optimizer simulation failed.");
                  }
                })
                .finally(() => setSimulating(false));
            }}
          >
            {simulating ? "Running isolated evaluation…" : "Run 6-Step Evaluation (Temp DB · 0 API calls)"}
          </button>
        }
      >
        {policy?.stats.length ? (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Complexity band</th>
                  <th>Component</th>
                  <th>Samples</th>
                  <th>Correctness</th>
                  <th>Avg latency</th>
                  <th>Avg tokens</th>
                  <th>Routing active</th>
                </tr>
              </thead>
              <tbody>
                {policy.stats.map((stat) => (
                  <tr key={`${stat.capability_key}-${stat.component_id}`}>
                    <td>{stat.capability_key}</td>
                    <td><code>{stat.component_id}</code></td>
                    <td className="mono">{stat.sample_count}</td>
                    <td className="mono">{stat.correctness_rate === null ? "Unknown" : `${Math.round(stat.correctness_rate * 100)}%`}</td>
                    <td className="mono">{stat.avg_latency_ms} ms</td>
                    <td className="mono">{stat.avg_tokens}</td>
                    <td>
                      <StatePill state={stat.eligible_for_routing ? "completed" : "pending"} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No labeled feedback collected in live database yet</h3>
            <p>
              Cross-run adaptation requires at least {policy?.min_sample_threshold ?? 5} labeled runs per band with a{" "}
              {policy?.switch_margin_threshold ?? 0.08} utility margin and stays conservative on cold-start or noisy
              splits. Use the isolated simulation button above to inspect the full 6-step adaptation lifecycle without
              mutating production SQLite or calling external providers.
            </p>
          </div>
        )}

        {simulation ? (
          <div style={{ marginTop: "1rem", borderTop: "1px solid var(--border-subtle, #273244)", paddingTop: "1rem" }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center", marginBottom: "0.75rem" }}>
              <span className="badge-tag badge-tag--teal">SIMULATED TEMP DB (0 API calls)</span>
              <span className="badge-tag badge-tag--indigo">Production DB mutated: No</span>
              <span className="mono" style={{ fontSize: "0.85rem" }}>
                {simulation.before_selected_component} ({Math.round(simulation.before_correctness_rate * 100)}%) →{" "}
                {simulation.after_selected_component} ({Math.round(simulation.after_correctness_rate * 100)}%)
              </span>
            </div>
            <p style={{ fontSize: "0.875rem", marginBottom: "0.75rem" }}>{simulation.methodology_note}</p>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Step</th>
                    <th>Stage</th>
                    <th>Band</th>
                    <th>Selected</th>
                    <th>Result</th>
                    <th>Observed behavior</th>
                  </tr>
                </thead>
                <tbody>
                  {simulation.steps.map((step) => (
                    <tr key={step.step}>
                      <td className="mono">{step.step}</td>
                      <td><strong>{step.title}</strong></td>
                      <td><code>{step.capability_key}</code></td>
                      <td><code>{step.selected_component}</code></td>
                      <td><StatePill state={step.passed ? "completed" : "failed"} /></td>
                      <td style={{ fontSize: "0.85rem" }}>{step.details}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
