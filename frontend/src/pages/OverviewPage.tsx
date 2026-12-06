import { useEffect, useRef, useState, type ReactElement } from "react";
import { ArrowRight, BarChart3, HelpCircle, RefreshCw } from "lucide-react";
import {
  fetchHealth,
  fetchModelsStatus,
  fetchRoutingPolicy,
  fetchTelemetryRuns,
  fetchTelemetrySummary,
  isRequestAbortError,
  type HealthResponse,
  type ModelsStatusResponse,
  type RoutingPolicyResponse,
  type TelemetryRunDTO,
  type TelemetrySummaryResponse,
} from "../lib/api";
import { InlineNotice, MetricTile, PageIntro, Panel, StatePill } from "../components/ui";

export function OverviewPage({
  onHealthUpdate,
  onNavigatePlayground,
  onNavigateBenchmarks,
  onInspectRun,
  onOpenGuide,
}: {
  onHealthUpdate?: (health: HealthResponse | null, error: string | null) => void;
  onNavigatePlayground: () => void;
  onNavigateBenchmarks: () => void;
  onInspectRun?: (runId: string) => void;
  onOpenGuide: () => void;
}): ReactElement {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<TelemetrySummaryResponse | null>(null);
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sourceErrors, setSourceErrors] = useState<{
    health?: string;
    summary?: string;
    models?: string;
    policy?: string;
    runs?: string;
  }>({});
  const [refreshNonce, setRefreshNonce] = useState(0);
  const onHealthUpdateRef = useRef(onHealthUpdate);
  onHealthUpdateRef.current = onHealthUpdate;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setSourceErrors({});
    const formatReason = (reason: unknown, fallback: string) =>
      reason instanceof Error ? reason.message : fallback;

    Promise.allSettled([
      fetchHealth(controller.signal),
      fetchTelemetrySummary(controller.signal),
      fetchModelsStatus(controller.signal),
      fetchRoutingPolicy(controller.signal),
      fetchTelemetryRuns(8, controller.signal),
    ])
      .then((results) => {
        if (controller.signal.aborted) return;
        const nextSourceErrors: {
          health?: string;
          summary?: string;
          models?: string;
          policy?: string;
          runs?: string;
        } = {};
        const failedNames: string[] = [];

        if (results[0].status === "fulfilled") {
          setHealth(results[0].value);
          onHealthUpdateRef.current?.(results[0].value, null);
        } else if (!isRequestAbortError(results[0].reason)) {
          const msg = formatReason(results[0].reason, "Health endpoint unreachable.");
          setHealth(null);
          nextSourceErrors.health = msg;
          failedNames.push("health");
          onHealthUpdateRef.current?.(null, msg);
        }

        if (results[1].status === "fulfilled") {
          setSummary(results[1].value);
        } else if (!isRequestAbortError(results[1].reason)) {
          setSummary(null);
          nextSourceErrors.summary = formatReason(results[1].reason, "Telemetry summary unavailable.");
          failedNames.push("telemetry summary");
        }

        if (results[2].status === "fulfilled") {
          setModels(results[2].value);
        } else if (!isRequestAbortError(results[2].reason)) {
          setModels(null);
          nextSourceErrors.models = formatReason(results[2].reason, "Model slot status unavailable.");
          failedNames.push("model status");
        }

        if (results[3].status === "fulfilled") {
          setPolicy(results[3].value);
        } else if (!isRequestAbortError(results[3].reason)) {
          setPolicy(null);
          nextSourceErrors.policy = formatReason(results[3].reason, "Routing policy unavailable.");
          failedNames.push("routing policy");
        }

        if (results[4].status === "fulfilled") {
          setRuns(results[4].value.runs);
        } else if (!isRequestAbortError(results[4].reason)) {
          setRuns([]);
          nextSourceErrors.runs = formatReason(results[4].reason, "Recent runs unavailable.");
          failedNames.push("execution runs");
        }

        setSourceErrors(nextSourceErrors);
        if (failedNames.length === 5) {
          setError("Backend API is unreachable. Ensure the FastAPI server is running and retry.");
        } else if (failedNames.length > 0) {
          setError(`Some backend telemetry sources are unavailable (${failedNames.join(", ")}).`);
        }
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Overview unavailable.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [refreshNonce]);

  const statusCounts = summary?.runs_by_status ?? {};
  const completedRuns = (statusCounts.completed ?? 0) + (statusCounts.success ?? 0);
  const failedRuns = (statusCounts.failed ?? 0) + (statusCounts.error ?? 0) + (statusCounts.verification_failed ?? 0);
  const rejectedRuns = statusCounts.rejected ?? 0;
  const budgetExhaustedRuns = statusCounts.budget_exhausted ?? 0;

  const componentStats = summary?.components ?? [];
  const maxExecutions = Math.max(1, ...componentStats.map((item) => item.execution_count));
  const modelCalls = componentStats
    .filter((component) => component.component_category === "model" || component.component_category === "verifier")
    .reduce((sum, component) => sum + component.execution_count, 0);

  const latencyValues = runs
    .map((run) => run.total_latency_ms)
    .filter((value): value is number => value !== null);
  const averageLatency = latencyValues.length > 0
    ? latencyValues.reduce((sum, value) => sum + value, 0) / latencyValues.length
    : null;

  const backendTileValue = health
    ? (health.database_ready === false ? "DEGRADED" : health.status.toUpperCase())
    : sourceErrors.health
    ? "Offline"
    : "Checking…";
  const backendTileDetail = health
    ? (health.database_ready === false ? "SQLite database unavailable" : `${health.configured_slots}/${health.total_slots} slots configured`)
    : sourceErrors.health
    ? sourceErrors.health
    : "Contacting /api/v1/health";
  const backendTileTone = health
    ? (health.database_ready === false ? "amber" : "teal")
    : sourceErrors.health
    ? "coral"
    : "amber";

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="INFERENCE CONTROL PLANE · SNH-AI-02"
        title="NeuroRoute Command"
        description="NeuroRoute intelligently selects the right computational workflow for each request, avoiding unnecessary model usage while maintaining appropriate verification."
        action={(
          <>
            <button type="button" className="btn-secondary" onClick={onOpenGuide}>
              <HelpCircle aria-hidden="true" />
              How NeuroRoute works
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setRefreshNonce((value) => value + 1)}
              disabled={loading}
            >
              <RefreshCw aria-hidden="true" />
              {loading ? "Refreshing…" : "Refresh"}
            </button>
          </>
        )}
      />

      {error ? <InlineNotice tone="warning" role="alert">{error}</InlineNotice> : null}

      <section className="hero-banner" aria-label="Product overview">
        <div className="hero-banner__copy">
          <div className="eyebrow">SMARTER ROUTING. LESS COMPUTATION.</div>
          <h2>Dynamic DAG orchestration for deterministic tools and LLMs</h2>
          <p>
            Instead of sending every prompt through one static model, NeuroRoute scores complexity in under a millisecond,
            routes pure arithmetic directly to an AST-validated calculator (zero external model calls), grounds document
            questions via lexical TF-IDF search, handles vision uploads safely, and applies bounded verification only when needed.
          </p>
        </div>
        <div className="hero-banner__actions">
          <button type="button" className="btn-primary" onClick={onNavigatePlayground}>
            Try NeuroRoute
            <ArrowRight aria-hidden="true" />
          </button>
          <button type="button" className="btn-secondary" onClick={onNavigateBenchmarks}>
            <BarChart3 aria-hidden="true" />
            View benchmark evidence
          </button>
        </div>
      </section>

      <div className="metric-grid">
        <MetricTile label="Backend status" value={backendTileValue} detail={backendTileDetail} tone={backendTileTone} />
        <MetricTile
          label="Recorded runs"
          value={summary?.total_runs === undefined ? "—" : String(summary.total_runs)}
          detail={`${completedRuns} completed · ${failedRuns} failed · ${rejectedRuns} rejected · ${budgetExhaustedRuns} budget capped`}
          tone="indigo"
        />
        <MetricTile
          label="Model executions"
          value={summary ? String(modelCalls) : "—"}
          detail="Observed model + verifier calls (not accuracy)"
          tone="teal"
        />
        <MetricTile
          label="Recent run latency"
          value={averageLatency === null ? "Unknown" : `${Math.round(averageLatency)} ms`}
          detail={runs.length > 0 ? `Mean across latest ${runs.length} runs` : "No recent runs loaded"}
          tone="amber"
        />
      </div>

      <div className="balanced-grid">
        <Panel
          title="Verified Benchmark Snapshot (5 Matched Arithmetic Cases)"
          subtitle="Persisted Phase 6B results from session 1de6d747 (not full-suite completion)"
          action={(
            <button type="button" className="btn-secondary btn-sm" onClick={onNavigateBenchmarks}>
              Open Benchmark Lab
            </button>
          )}
        >
          <div className="metric-grid metric-grid--3">
            <MetricTile label="Model calls saved" value="40%" detail="3 vs 5 fixed calls (N=5 arithmetic)" tone="teal" />
            <MetricTile label="Tokens vs lightweight" value="-76.3%" detail="80 vs 337 tokens (N=5 arithmetic)" tone="indigo" />
            <MetricTile label="Tokens vs advanced" value="-92.4%" detail="80 vs 1,053 tokens (N=5 arithmetic)" tone="teal" />
          </div>
          <p style={{ margin: "12px 0 0", fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
            On the 5 matched arithmetic cases (<code>arith-001</code>–<code>arith-005</code>), all three pipelines scored 100% (5/5),
            while NeuroRoute reduced median latency to <code>3,310.51 ms</code> (vs <code>4,496.36 ms</code> lightweight and{" "}
            <code>10,154.88 ms</code> advanced). The full 20-case suite halted cleanly at <code>17/60</code> pairs due to Gemini free-tier{" "}
            <code>HTTP 429</code> quota exhaustion.
          </p>
        </Panel>

        <Panel
          title="How Adaptive Routing Works"
          subtitle="First-time walkthrough across 3 core mechanisms"
        >
          <div className="stack-sm" style={{ fontSize: "14px", color: "var(--text-secondary)", lineHeight: 1.6 }}>
            <div>
              <strong style={{ color: "var(--text-primary)" }}>1. Start safely offline:</strong>{" "}
              Open <strong>Inference Playground</strong> and click the <strong>Arithmetic</strong> preset (<code>Calculate 247 * 36</code>).
              It executes locally in milliseconds without contacting external APIs.
            </div>
            <div>
              <strong style={{ color: "var(--text-primary)" }}>2. Inspect any workflow:</strong>{" "}
              Every run generates a Directed Acyclic Graph (DAG) saved in SQLite—inspect nodes, dependencies, and status in{" "}
              <strong>Workflow Explorer</strong>.
            </div>
            <div>
              <strong style={{ color: "var(--text-primary)" }}>3. Operational telemetry vs benchmarks:</strong>{" "}
              Counts above measure local API usage, not benchmark accuracy. Open <strong>Benchmark Lab</strong> for offline-graded cohorts.
            </div>
          </div>
        </Panel>
      </div>

      <div className="two-col-grid">
        <Panel
          title="Recent execution activity"
          subtitle="Latest persisted operations from local SQLite telemetry"
        >
          {runs.length > 0 ? (
            <div className="activity-list">
              {runs.map((run) => (
                <div className="activity-row" key={run.run_id}>
                  <div className="activity-row__main">
                    <div className="activity-row__meta">
                      <code>{run.run_id.slice(0, 12)}</code>
                      <span>{run.endpoint}</span>
                      <span>{run.total_tokens === null ? "Tokens unknown" : `${run.total_tokens} tok`}</span>
                    </div>
                    <div className="activity-row__summary">{run.request_summary || "No request summary"}</div>
                  </div>
                  <StatePill state={run.status} />
                  <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                    <span className="activity-row__latency">
                      {run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}
                    </span>
                    {run.endpoint === "/api/v1/infer" && onInspectRun ? (
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={() => onInspectRun(run.run_id)}
                      >
                        DAG
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          ) : sourceErrors.runs ? (
            <div className="empty-state">
              <h3>Execution activity unavailable</h3>
              <p>{sourceErrors.runs}</p>
            </div>
          ) : (
            <div className="empty-state">
              <h3>No execution activity</h3>
              <p>Execute a safe arithmetic query in Inference Playground to record telemetry.</p>
            </div>
          )}
        </Panel>

        <div className="stack-md">
          <Panel
            title="Configured model slots"
            subtitle="Env configuration status (not live connection verification)"
          >
            {models?.slots?.length ? (
              <div>
                {models.slots.map((slot) => (
                  <div className="health-row" key={slot.slot}>
                    <div>
                      <strong style={{ display: "block", textTransform: "capitalize" }}>{slot.slot}</strong>
                      <code style={{ fontSize: "12px", color: "var(--text-secondary)" }}>
                        {slot.provider} / {slot.model_id}
                      </code>
                    </div>
                    <span className={`badge-tag ${slot.configured ? "badge-tag--teal" : "badge-tag--amber"}`}>
                      {slot.configured ? "Configured" : "Unconfigured"}
                    </span>
                  </div>
                ))}
              </div>
            ) : sourceErrors.models ? (
              <div className="empty-state">
                <h3>Model status unavailable</h3>
                <p>{sourceErrors.models}</p>
              </div>
            ) : loading ? (
              <div className="empty-state">
                <h3>Checking model slots…</h3>
                <p>Querying /api/v1/models/status.</p>
              </div>
            ) : (
              <div className="empty-state">
                <h3>Model status unavailable</h3>
                <p>No model slot data was returned.</p>
              </div>
            )}
          </Panel>

          <Panel
            title="Historical routing optimizer"
            subtitle={`Minimum labeled sample threshold: ${policy?.min_sample_threshold ?? 5}`}
          >
            {policy?.stats.length ? (
              <div>
                {policy.stats.map((stat) => (
                  <div className="health-row" key={`${stat.capability_key}-${stat.component_id}`}>
                    <span>{stat.capability_key} · <code>{stat.component_id}</code></span>
                    <strong>{stat.sample_count} samples</strong>
                  </div>
                ))}
              </div>
            ) : sourceErrors.policy ? (
              <div className="empty-state">
                <h3>Routing policy unavailable</h3>
                <p>{sourceErrors.policy}</p>
              </div>
            ) : (
              <div className="empty-state">
                <h3>No live feedback evidence yet</h3>
                <p>Zero human feedback labels exist in local telemetry; default heuristic/policy rules apply.</p>
              </div>
            )}
          </Panel>
        </div>
      </div>

      <Panel
        title="Component utilization"
        subtitle="Measured component executions across persisted telemetry (separate proportional bars)"
      >
        {componentStats.length > 0 ? (
          <div className="utilization-list">
            {componentStats.map((component) => {
              const pct = Math.max(3, Math.round((component.execution_count / maxExecutions) * 100));
              return (
                <div className="utilization-item" key={component.component_id}>
                  <div className="utilization-item__top">
                    <div>
                      <code style={{ fontWeight: 600 }}>{component.component_id}</code>{" "}
                      <span style={{ color: "var(--text-secondary)" }}>({component.component_category})</span>
                    </div>
                    <div className="mono" style={{ color: "var(--text-secondary)" }}>
                      <strong style={{ color: "var(--text-primary)" }}>{component.execution_count}</strong> runs ·{" "}
                      {Number.isFinite(component.avg_latency_ms)
                        ? `${component.avg_latency_ms.toFixed(1)} ms avg`
                        : "Latency unavailable"}
                    </div>
                  </div>
                  <div className="utilization-item__track" aria-hidden="true">
                    <span className="utilization-item__fill" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        ) : sourceErrors.summary ? (
          <div className="empty-state">
            <h3>Component telemetry unavailable</h3>
            <p>{sourceErrors.summary}</p>
          </div>
        ) : (
          <div className="empty-state">
            <h3>No component telemetry</h3>
            <p>Component counts will populate after your first run.</p>
          </div>
        )}
      </Panel>
    </div>
  );
}
