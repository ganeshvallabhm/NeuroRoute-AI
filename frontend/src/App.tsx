import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactElement,
} from "react";
import {
  Activity,
  CircleAlert,
  Download,
  RefreshCw,
  Search,
  Square,
  RotateCcw,
  Boxes,
  BrainCircuit,
  FileClock,
  Gauge,
  Menu,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Workflow,
  X,
  FileText,
  Image,
  Settings2,
  Play,
  Sparkles,
} from "lucide-react";
import {
  fetchComponents,
  cancelBenchmark,
  dryRunBenchmark,
  fetchBenchmarkDatasets,
  fetchBenchmarkResults,
  fetchBenchmarkSession,
  fetchBenchmarkSessions,
  fetchDocuments,
  fetchHealth,
  fetchModelsStatus,
  fetchRunWorkflow,
  fetchRoutingPolicy,
  fetchTelemetryRuns,
  fetchTelemetrySummary,
  runAdaptiveInference,
  submitRunFeedback,
  uploadDocumentFile,
  testModelConnectivity,
  isRequestAbortError,
  isRequestTimeoutError,
  getBenchmarkExportUrl,
  resumeBenchmark,
  startBenchmark,
  type BenchmarkConfigurationDTO,
  type BenchmarkDatasetDTO,
  type BenchmarkDryRunDTO,
  type BenchmarkPipeline,
  type BenchmarkResultDTO,
  type BenchmarkSessionDTO,
  type BenchmarkSessionStatus,
  type ComponentsResponse,
  type InferResponseDTO,
  type ModelsStatusResponse,
  type OptimizationPreference,
  type TelemetryRunDTO,
  type TelemetrySummaryResponse,
  type RoutingPolicyResponse,
  type WorkflowNodeDTO,
  type DocumentSummaryDTO,
  type HealthResponse,
} from "./lib/api";
const WorkflowCanvas = lazy(() =>
  import("./components/WorkflowCanvas").then((module) => ({ default: module.WorkflowCanvas })),
);

type PageId = "overview" | "playground" | "workflow" | "models" | "benchmarks" | "history" | "architecture";

const nav: Array<{ id: PageId; label: string; icon: typeof Gauge; group: "COMMAND" | "ROUTING" | "OBSERVABILITY" }> = [
  { id: "overview", label: "Overview", icon: Gauge, group: "COMMAND" },
  { id: "playground", label: "Inference Playground", icon: BrainCircuit, group: "COMMAND" },
  { id: "workflow", label: "Workflow Explorer", icon: Workflow, group: "ROUTING" },
  { id: "models", label: "Model Registry", icon: Boxes, group: "ROUTING" },
  { id: "benchmarks", label: "Benchmark Lab", icon: Activity, group: "ROUTING" },
  { id: "history", label: "Execution History", icon: FileClock, group: "OBSERVABILITY" },
  { id: "architecture", label: "Architecture", icon: Network, group: "OBSERVABILITY" },
];

const queryPresets = [
  { label: "Arithmetic", query: "Calculate 247 * 36", note: "Zero model calls" },
  { label: "Simple factual", query: "What is the capital of France?", note: "Unverified low-risk" },
  { label: "Document grounded", query: "According to the uploaded document, summarize the key policy.", note: "Requires TXT/PDF" },
  { label: "Compound doc + math", query: "Based on the uploaded document, calculate 247 * 36 and summarize the key policy.", note: "Requires TXT/PDF" },
  { label: "Image analysis", query: "Describe the main color and object visible in this image.", note: "Requires PNG/JPEG" },
  { label: "Verification failure", query: "Return a JSON summary of NeuroRoute with the keys answer and status.", note: "May trigger correction" },
  { label: "Budget exhaustion", query: "What is the capital of France?", note: "Set model calls to 0" },
];

function PageIntro({ eyebrow, title, description, action }: {
  eyebrow: string;
  title: string;
  description: string;
  action?: ReactElement;
}) {
  return (
    <header className="page-intro">
      <div className="page-intro__copy"><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>
      {action ? <div className="page-intro__action">{action}</div> : null}
    </header>
  );
}

function Panel({ title, subtitle, action, children, className = "" }: {
  title?: string;
  subtitle?: string;
  action?: ReactElement;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`surface-panel ${className}`}>
      {title || subtitle || action ? (
        <header className="surface-panel__header">
          <div>{title ? <h2>{title}</h2> : null}{subtitle ? <p>{subtitle}</p> : null}</div>
          {action ? <div className="surface-panel__action">{action}</div> : null}
        </header>
      ) : null}
      {children}
    </section>
  );
}

function StatePill({ state }: { state: string }) {
  return <span className={`state-pill state-pill--${state}`}>{state.replaceAll("-", " ")}</span>;
}

function MetricTile({ label, value, detail, tone = "neutral" }: {
  label: string;
  value: string;
  detail: string;
  tone?: "violet" | "cyan" | "green" | "amber" | "coral" | "neutral";
}) {
  return <div className={`metric-tile metric-tile--${tone}`}><span className="metric-tile__label">{label}</span><strong className="metric-tile__value">{value}</strong><span className="metric-tile__detail">{detail}</span></div>;
}

type BackendConnectionStatus = "checking" | "connected" | "degraded" | "unreachable";

function InferencePage({ backendStatus }: { backendStatus: BackendConnectionStatus }) {
  const [query, setQuery] = useState("");
  const [preference, setPreference] = useState<OptimizationPreference>("balanced");
  const [maxModelCalls, setMaxModelCalls] = useState(4);
  const [maxExecutionSeconds, setMaxExecutionSeconds] = useState(30);
  const [maxTokenBudget, setMaxTokenBudget] = useState(8000);
  const [maxEscalations, setMaxEscalations] = useState(2);
  const [docs, setDocs] = useState<DocumentSummaryDTO[]>([]);
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const [imageBase64, setImageBase64] = useState<string | null>(null);
  const [imageMime, setImageMime] = useState<string | null>(null);
  const [imageName, setImageName] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<InferResponseDTO | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [budgetOpen, setBudgetOpen] = useState(false);
  const requestController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchDocuments(controller.signal).then((value) => {
      if (!controller.signal.aborted) setDocs(value.documents);
    }).catch((err) => {
      if (!isRequestAbortError(err) && !controller.signal.aborted) setError("Document list unavailable.");
    });
    return () => controller.abort();
  }, []);

  const uploadDocument = async (file: File | undefined) => {
    if (!file) return;
    try {
      const uploaded = await uploadDocumentFile(file);
      setSelectedDocs((current) => Array.from(new Set([...current, uploaded.document_id])));
      setDocs((await fetchDocuments()).documents);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed.");
    }
  };

  const attachImage = (file: File | undefined) => {
    if (!file) {
      setImageBase64(null);
      setImageMime(null);
      setImageName(null);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result ?? "");
      setImageBase64(dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl);
      setImageMime(file.type || "image/png");
      setImageName(file.name);
    };
    reader.readAsDataURL(file);
  };

  const execute = async () => {
    if (!query.trim() || running) return;
    requestController.current?.abort();
    requestController.current = new AbortController();
    setRunning(true);
    setError(null);
    setFeedback(null);
    try {
      const response = await runAdaptiveInference({
        query: query.trim(),
        optimization_preference: preference,
        document_ids: selectedDocs,
        image_base64: imageBase64,
        image_content_type: imageMime,
        max_model_calls: maxModelCalls,
        max_execution_seconds: maxExecutionSeconds,
        max_token_budget: maxTokenBudget,
        max_escalations: maxEscalations,
      }, requestController.current.signal);
      setResult(response);
    } catch (err) {
      if (isRequestAbortError(err)) return;
        if (isRequestTimeoutError(err)) {
          setError("Inference request timed out.");
          return;
        }
      setError(err instanceof Error ? err.message : "Inference request failed.");
    } finally {
      setRunning(false);
    }
  };

  const submitFeedback = async (correct: boolean) => {
    if (!result) return;
    try {
      await submitRunFeedback(result.run_id, correct);
      setFeedback(correct ? "Positive feedback recorded." : "Negative feedback recorded.");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Feedback submission failed.");
    }
  };

  const costCoverage = result?.cost_coverage;

  const statusBadgeLabel = backendStatus === "connected"
    ? "LIVE BACKEND"
    : backendStatus === "degraded"
    ? "BACKEND DEGRADED"
    : backendStatus === "unreachable"
    ? "BACKEND OFFLINE"
    : "CHECKING BACKEND";

  return (
    <div className="page-stack playground-page">
      <PageIntro eyebrow="INFERENCE WORKSPACE · SNH-AI-02" title="Inference Playground" description="Submit real requests through the NeuroRoute adaptive DAG." action={<span className="preview-flag"><span className="preview-flag__dot" />{statusBadgeLabel}</span>} />
      <Panel className="composer-panel">
        <div className="composer-topline">
          <div><span className="eyebrow">REQUEST COMPOSER</span><small>Real inference · bounded execution</small></div>
          <button className="budget-button" type="button" onClick={() => setBudgetOpen(true)}><Settings2 aria-hidden="true" />Budget</button>
        </div>
        <label className="composer-label" htmlFor="neuro-query">Request</label>
        <textarea id="neuro-query" aria-label="Inference query" className="query-input" value={query} onChange={(event) => setQuery(event.target.value)} rows={3} placeholder="Enter a query, document question, calculation, or vision task…" />
        <div className="composer-controls">
          <div className="composer-attachments">
            <label className="button-like upload-button"><input type="file" accept=".txt,.pdf" onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; void uploadDocument(file); }} /><FileText aria-hidden="true" />Add PDF/TXT</label>
            <label className="button-like upload-button"><input type="file" accept="image/png,image/jpeg" onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; attachImage(file); }} /><Image aria-hidden="true" />Add image</label>
            {docs.map((doc) => (
              <label className="file-chip" key={doc.document_id}>
                <input type="checkbox" checked={selectedDocs.includes(doc.document_id)} onChange={() => setSelectedDocs((current) => current.includes(doc.document_id) ? current.filter((id) => id !== doc.document_id) : [...current, doc.document_id])} />
                {doc.filename}
              </label>
            ))}
            {imageName ? <span className="file-chip">{imageName}<button type="button" aria-label="Remove image" onClick={() => attachImage(undefined)}><X aria-hidden="true" /></button></span> : null}
          </div>
          <div className="composer-submit">
            <label className="mode-select-label" htmlFor="optimization-mode">Mode</label>
            <select id="optimization-mode" className="select-control select-control--compact" value={preference} onChange={(event) => setPreference(event.target.value as OptimizationPreference)}>
              <option value="balanced">Balanced</option><option value="speed">Speed</option><option value="cost_efficiency">Cost efficiency</option><option value="reliability">Reliability</option>
            </select>
            <button className="run-button" type="button" disabled={running || !query.trim()} onClick={() => void execute()}>{running ? <span className="button-spinner" /> : <Play aria-hidden="true" />}{running ? "Executing…" : "Run inference"}</button>
          </div>
        </div>
        <div className="scenario-picker">
          <div className="scenario-picker__label"><Sparkles aria-hidden="true" /><span>Example requests</span></div>
          <div className="scenario-picker__items">
            {queryPresets.map((preset) => (
              <button
                type="button"
                key={preset.label}
                className="scenario-chip"
                title={preset.note}
                onClick={() => {
                  setQuery(preset.query);
                  if (preset.label === "Budget exhaustion") setMaxModelCalls(0);
                  else if (maxModelCalls === 0) setMaxModelCalls(4);
                }}
              >{preset.label}</button>
            ))}
          </div>
        </div>
        {error ? <div className="inline-notice inline-notice--warning" role="alert">{error}</div> : null}
      </Panel>

      {budgetOpen ? (
        <div className="drawer-layer" role="dialog" aria-modal="true" aria-label="Execution budget">
          <button className="drawer-scrim" type="button" aria-label="Close execution budget" onClick={() => setBudgetOpen(false)} />
          <aside className="side-drawer">
            <header className="side-drawer__header"><div><div className="eyebrow">EXECUTION BUDGET</div><h2>Computational limits</h2></div><button type="button" aria-label="Close budget" onClick={() => setBudgetOpen(false)}><X aria-hidden="true" /></button></header>
            <div className="side-drawer__content">
              <div className="budget-fields">
                <label className="form-field"><span>Maximum model calls</span><div className="number-input-wrap"><input type="number" min={0} max={20} value={maxModelCalls} onChange={(event) => setMaxModelCalls(Math.min(20, Math.max(0, Number(event.target.value))))} /><small>calls</small></div></label>
                <label className="form-field"><span>Maximum duration</span><div className="number-input-wrap"><input type="number" min={1} max={120} value={maxExecutionSeconds} onChange={(event) => setMaxExecutionSeconds(Math.min(120, Math.max(1, Number(event.target.value))))} /><small>seconds</small></div></label>
                <label className="form-field"><span>Maximum token budget</span><div className="number-input-wrap"><input type="number" min={64} max={100000} value={maxTokenBudget} onChange={(event) => setMaxTokenBudget(Math.min(100000, Math.max(64, Number(event.target.value))))} /><small>tokens</small></div></label>
                <label className="form-field"><span>Maximum escalations</span><div className="number-input-wrap"><input type="number" min={0} max={5} value={maxEscalations} onChange={(event) => setMaxEscalations(Math.min(5, Math.max(0, Number(event.target.value))))} /><small>attempts</small></div></label>
              </div>
              <button className="run-button drawer-apply" type="button" onClick={() => setBudgetOpen(false)}>Apply limits</button>
            </div>
          </aside>
        </div>
      ) : null}

      {result ? (
        <>
          <div className="playground-grid">
            <Panel title="Computational workflow" subtitle={`${result.workflow_graph.nodes.length} nodes · revision ${result.workflow_graph.revision}`} action={<span className="live-graph-badge"><span />LIVE DAG</span>} className="workflow-panel">
              <Suspense fallback={<div className="graph-loading">Loading workflow…</div>}>
                <WorkflowCanvas graph={result.workflow_graph} compact={false} />
              </Suspense>
              <div className="graph-caption"><span>Actual backend graph</span><span className="mono-label">FIT · PAN · ZOOM · INSPECT</span></div>
            </Panel>
            <Panel title="Response" subtitle={result.execution_status} action={<StatePill state={result.answer_assurance} />} className="response-panel">
              <div className="assurance-block"><div className="assurance-block__head"><Sparkles aria-hidden="true" /><strong>Assurance</strong></div><p>{result.answer_assurance.replaceAll("_", " ")}</p></div>
              <div className="response-copy">{result.final_answer ?? "No final answer was produced."}</div>
              {result.partial_results && Object.keys(result.partial_results).length > 0 ? <div className="evidence-block"><div className="evidence-block__title"><strong>Partial results</strong></div><pre>{JSON.stringify(result.partial_results, null, 2)}</pre></div> : null}
              {result.evidence_citations.length > 0 ? <div className="evidence-block"><div className="evidence-block__title"><strong>Evidence</strong></div>{result.evidence_citations.map((citation) => <div className="evidence-item" key={citation.chunk_id}><strong>{citation.source_filename}</strong><p>{citation.excerpt}</p></div>)}</div> : null}
              {result.verification_results.length > 0 ? <div className="routing-explanation"><div className="eyebrow">VERIFICATION</div>{result.verification_results.map((check) => <p key={check.check_name}><strong>{check.check_name}: </strong>{check.details}</p>)}</div> : null}
              <div className="routing-explanation"><div className="eyebrow">ROUTING EXPLANATION</div><p>{result.request_analysis.detected_task_types.join(" · ")}</p></div>
              <div className="response-actions">
                <span className="feedback-control">Useful?</span>
                <div>
                  <button type="button" onClick={() => void submitFeedback(true)}>Correct</button>
                  <button type="button" onClick={() => void submitFeedback(false)}>Incorrect</button>
                </div>
                {feedback ? <small>{feedback}</small> : null}
              </div>
            </Panel>
          </div>
          <Panel title="Execution telemetry" subtitle="Measured backend telemetry" className="telemetry-panel">
            <div className="telemetry-grid">
              <MetricTile label="Model calls" value={String(result.model_calls)} detail={`of ${maxModelCalls}`} tone="violet" />
              <MetricTile label="Latency" value={`${Math.round(result.total_latency_ms)} ms`} detail="total execution" tone="cyan" />
              <MetricTile label="Tokens" value={result.total_tokens === null ? "Unknown" : String(result.total_tokens)} detail="provider reported" tone="green" />
              <MetricTile label="Escalations" value={String(result.escalation_events.length)} detail="bounded attempts" tone="amber" />
            </div>
            <div className="termination-row"><span>Cost: <strong>{costCoverage?.complete ? (costCoverage.value === null ? "Unknown" : `$${costCoverage.value}`) : "Partially known"}</strong></span><span>Status: <strong>{result.execution_status}</strong></span><span>Termination: <strong>{result.termination_reason}</strong></span></div>
          </Panel>
        </>
      ) : (
        <Panel><div className="empty-state"><h3>No response yet</h3><p>Submit a request to execute the real adaptive workflow.</p></div></Panel>
      )}
    </div>
  );
}

function WorkflowPage() {
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<{ workflow_graph: InferResponseDTO["workflow_graph"] | null; graph_revisions: InferResponseDTO["workflow_graph"][] } | null>(null);
  const [selectedNode, setSelectedNode] = useState<WorkflowNodeDTO | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTelemetryRuns(50, controller.signal).then((response) => {
      if (controller.signal.aborted) return;
      setRuns(response.runs);
      const inferenceRun = response.runs.find((run) => run.endpoint === "/api/v1/infer");
      if (inferenceRun) setSelectedRun(inferenceRun.run_id);
    }).catch((err) => {
      if (isRequestAbortError(err) || controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : "Unable to load execution history.");
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedRun) return;
    const controller = new AbortController();
    setError(null);
    void fetchRunWorkflow(selectedRun, controller.signal).then((value) => {
      if (!controller.signal.aborted) {
        setWorkflow({ workflow_graph: value.workflow_graph, graph_revisions: value.graph_revisions });
      }
    }).catch((err) => {
      if (isRequestAbortError(err) || controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : "Unable to load workflow.");
    });
    return () => controller.abort();
  }, [selectedRun]);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="EXECUTION GRAPH · LIVE" title="Workflow Explorer" description="Inspect the real DAG and revision history from persisted inference runs." />
      {error ? <div className="inline-notice inline-notice--warning" role="alert">{error}</div> : null}
      <Panel title="Run selection" subtitle="Newest persisted inference runs">
        <select className="select-control" value={selectedRun ?? ""} onChange={(event) => setSelectedRun(event.target.value)}>
          <option value="">Select a run</option>
          {runs.filter((run) => run.endpoint === "/api/v1/infer").map((run) => <option value={run.run_id} key={run.run_id}>{run.run_id.slice(0, 12)} · {run.status}</option>)}
        </select>
      </Panel>
      <Panel title="Workflow graph" subtitle="Zoom, pan, inspect nodes, and select a revision" className="workflow-explorer-canvas-panel">
        {workflow?.workflow_graph ? (
          <Suspense fallback={<div className="empty-state"><h3>Loading workflow</h3><p>Preparing the graph renderer.</p></div>}>
            <WorkflowCanvas graph={workflow.workflow_graph} onSelectNode={setSelectedNode} />
          </Suspense>
        ) : <div className="empty-state"><h3>No workflow selected</h3><p>Choose an inference run or submit a real request.</p></div>}
      </Panel>
      {selectedNode ? <Panel title={selectedNode.node_id} subtitle={selectedNode.component_id}><StatePill state={selectedNode.status} /><p>{selectedNode.error_message ?? "No node error."}</p><code>Latency: {selectedNode.latency_ms === null ? "Unknown" : `${selectedNode.latency_ms} ms`}</code></Panel> : null}
    </div>
  );
}

function OverviewPage({
  onHealthUpdate,
}: {
  onHealthUpdate?: (health: HealthResponse | null, error: string | null) => void;
}) {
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
        if (isRequestAbortError(err) || controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Overview unavailable.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refreshNonce]);

  const statusCounts = summary?.runs_by_status ?? {};
  const successfulRuns = Object.entries(statusCounts)
    .filter(([status]) => status === "completed" || status === "success")
    .reduce((sum, [, count]) => sum + count, 0);
  const failedRuns = Object.entries(statusCounts)
    .filter(([status]) => status === "failed" || status === "error")
    .reduce((sum, [, count]) => sum + count, 0);
  const componentStats = summary?.components ?? [];
  const modelCalls = componentStats
    .filter((component) => component.component_category === "model" || component.component_category === "verifier")
    .reduce((sum, component) => sum + component.execution_count, 0) ?? 0;
  const latencyValues = runs.map((run) => run.total_latency_ms).filter((value): value is number => value !== null);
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
    ? (health.database_ready === false ? "amber" : "green")
    : sourceErrors.health
    ? "coral"
    : "amber";

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="SYSTEM OVERVIEW · LOCAL"
        title="NeuroRoute Command"
        description="Measured backend health, execution volume, and cost coverage."
        action={(
          <button type="button" className="button-like" onClick={() => setRefreshNonce((n) => n + 1)} disabled={loading}>
            <RefreshCw aria-hidden="true" />{loading ? "Refreshing…" : "Refresh"}
          </button>
        )}
      />
      {error ? <div className="inline-notice inline-notice--warning" role="alert"><CircleAlert aria-hidden="true" />{error}</div> : null}
      <div className="overview-metrics-grid">
        <MetricTile label="Backend" value={backendTileValue} detail={backendTileDetail} tone={backendTileTone} />
        <MetricTile label="Total runs" value={summary?.total_runs === undefined ? "—" : String(summary.total_runs)} detail="persisted executions" tone="violet" />
        <MetricTile label="Successful" value={summary ? String(successfulRuns) : "—"} detail="completed runs" tone="green" />
        <MetricTile label="Failed" value={summary ? String(failedRuns) : "—"} detail="failed or errored runs" tone="coral" />
        <MetricTile label="Model calls" value={summary ? String(modelCalls) : "—"} detail="measured model executions" tone="cyan" />
        <MetricTile label="Latency" value={averageLatency === null ? "Unknown" : `${Math.round(averageLatency)} ms`} detail="recent-run average" tone="cyan" />
        <MetricTile label="Provider tokens" value={summary?.total_provider_reported_tokens === undefined ? "—" : String(summary.total_provider_reported_tokens)} detail="reported provider total" tone="amber" />
        <MetricTile label="Escalations" value="Not exposed" detail="aggregate unavailable from telemetry API" tone="amber" />
      </div>
      <div className="overview-layout">
        <Panel title="Recent execution activity" subtitle="Latest persisted backend runs" className="overview-activity-panel">
          {runs.length > 0 ? (
            <div className="activity-list">{runs.map((run) => <div className="activity-row" key={run.run_id}><div><code>{run.run_id.slice(0, 12)}</code><span>{run.request_summary || "No request summary"}</span></div><StatePill state={run.status} /><strong>{run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}</strong></div>)}</div>
          ) : sourceErrors.runs ? (
            <div className="empty-state"><h3>Execution activity unavailable</h3><p>{sourceErrors.runs}</p></div>
          ) : (
            <div className="empty-state"><h3>No execution activity</h3><p>Execute a request to begin telemetry.</p></div>
          )}
        </Panel>
        <div className="overview-side-column">
          <Panel title="Configured models" subtitle="Live slot registry">
            {models?.slots?.length ? (
              models.slots.map((slot) => <div className="health-row" key={slot.slot}><span>{slot.slot}</span><strong>{slot.configured ? "Configured" : "Unconfigured"}</strong></div>)
            ) : sourceErrors.models ? (
              <div className="empty-state"><h3>Model status unavailable</h3><p>{sourceErrors.models}</p></div>
            ) : loading ? (
              <div className="empty-state"><h3>Checking model slots…</h3><p>Querying /api/v1/models/status.</p></div>
            ) : (
              <div className="empty-state"><h3>Model status unavailable</h3><p>No model slot data was returned.</p></div>
            )}
          </Panel>
          <Panel title="Routing policy" subtitle="Historical labeled evidence">
            {policy?.stats.length ? (
              policy.stats.map((stat) => <div className="health-row" key={`${stat.capability_key}-${stat.component_id}`}><span>{stat.component_id}</span><strong>{stat.sample_count} samples</strong></div>)
            ) : sourceErrors.policy ? (
              <div className="empty-state"><h3>Routing policy unavailable</h3><p>{sourceErrors.policy}</p></div>
            ) : (
              <div className="empty-state"><h3>No routing evidence</h3><p>The 5-sample threshold has not been reached.</p></div>
            )}
          </Panel>
        </div>
      </div>
      <Panel title="Component utilization" subtitle="Measured component execution counts">
        {componentStats.length ? (
          <div className="component-utilization">{componentStats.map((component) => <div className="utilization-row" key={component.component_id}><span><code>{component.component_id}</code><small>{component.component_category}</small></span><strong>{component.execution_count}</strong><em>{Number.isFinite(component.avg_latency_ms) ? `${component.avg_latency_ms.toFixed(1)} ms avg` : "Latency unavailable"}</em></div>)}</div>
        ) : sourceErrors.summary ? (
          <div className="empty-state"><h3>Component telemetry unavailable</h3><p>{sourceErrors.summary}</p></div>
        ) : (
          <div className="empty-state"><h3>No component telemetry</h3><p>Component utilization will appear after execution.</p></div>
        )}
      </Panel>
    </div>
  );
}

function ModelsPage() {
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [components, setComponents] = useState<ComponentsResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const probeController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchModelsStatus(controller.signal), fetchComponents(controller.signal), fetchRoutingPolicy(controller.signal)])
      .then(([modelStatus, componentStatus, routingPolicy]) => {
        if (controller.signal.aborted) return;
        setModels(modelStatus);
        setComponents(componentStatus);
        setPolicy(routingPolicy);
        setError(null);
      })
      .catch((err) => {
        if (isRequestAbortError(err) || controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Model registry unavailable.");
      });
    return () => {
      controller.abort();
      probeController.current?.abort();
    };
  }, []);

  const probe = async (slot?: "lightweight" | "advanced" | "vision" | "verifier") => {
    probeController.current?.abort();
    probeController.current = new AbortController();
    setMessage("Testing provider connectivity…");
    try {
      const response = await testModelConnectivity(slot, "Reply with OK.", probeController.current.signal);
      setMessage(`${response.results.length} slot probe(s) completed; ${response.connected_count} reachable.`);
    } catch (err) {
      if (isRequestAbortError(err)) return;
      if (isRequestTimeoutError(err)) {
        setMessage("Connectivity probe timed out.");
        return;
      }
      setMessage(err instanceof Error ? err.message : "Connectivity probe failed.");
    }
  };

  return (
    <div className="page-stack">
      <PageIntro eyebrow="MODEL ASSIGNMENTS · LIVE STATUS" title="Model Registry" description="Configured provider slots and allowlisted computational components." action={<button className="run-button" type="button" onClick={() => void probe()}>Test all connections</button>} />
      {error ? <div className="inline-notice inline-notice--warning" role="alert"><CircleAlert aria-hidden="true" />{error}</div> : null}
      {message ? <div className="inline-notice" role="status">{message}</div> : null}
      <div className="model-slot-grid">
        {models?.slots.map((slot) => (
          <Panel key={slot.slot} className="model-slot-card">
            <div className="model-slot-card__top"><div className="model-slot-icon"><Boxes aria-hidden="true" /></div><span className="model-slot-label">{slot.slot} slot</span></div>
            <div className="model-slot-card__id"><code>{slot.model_id}</code><span>{slot.provider}</span></div>
            <div className="model-slot-card__status"><span><i className={`status-indicator${slot.configured ? "" : " status-indicator--preview"}`} />{slot.configured ? "configured" : "unconfigured"}</span></div>
            {slot.missing_reason ? <p className="table-secondary">{slot.missing_reason}</p> : null}
            <button className="button-like" type="button" onClick={() => void probe(slot.slot)}>Test connection</button>
          </Panel>
        ))}
      </div>
      <Panel title="Capability components" subtitle={`${components?.total_count ?? 0} allowlisted components`}>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Component</th><th>Category</th><th>Capabilities</th><th>Timeout</th></tr></thead><tbody>
          {components?.components.map((component) => <tr key={component.component_id}><td><code>{component.component_id}</code></td><td>{component.category}</td><td>{component.capabilities.join(", ")}</td><td>{component.timeout_seconds}s</td></tr>)}
        </tbody></table></div>
      </Panel>
      <Panel title="Routing policy" subtitle={`Minimum evidence threshold: ${policy?.min_sample_threshold ?? "Unknown"}`}>
        {policy?.stats.map((stat) => <div className="route-summary-list" key={`${stat.capability_key}-${stat.component_id}`}><div><span>{stat.capability_key} · {stat.component_id}</span><strong>{stat.sample_count} samples · {stat.correctness_rate === null ? "no rate" : `${Math.round(stat.correctness_rate * 100)}%`}</strong></div></div>)}
      </Panel>
    </div>
  );
}

function HistoryPage() {
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTelemetryRuns(50, controller.signal).then((response) => {
      if (controller.signal.aborted) return;
      setRuns(response.runs);
      setError(null);
    }).catch((err) => {
      if (isRequestAbortError(err) || controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : "Unable to load history.");
    });
    return () => controller.abort();
  }, []);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="PERSISTED OBSERVABILITY" title="Execution History" description="Recent inference, tool, upload, and provider events from SQLite." />
      {error ? <div className="inline-notice inline-notice--warning" role="alert"><CircleAlert aria-hidden="true" />{error}</div> : null}
      <Panel title="Recent runs" subtitle={`${runs.length} persisted runs loaded`}>
        {runs.length ? (
          <div className="table-scroll"><table className="data-table"><thead><tr><th>Run</th><th>Endpoint</th><th>Status</th><th>Latency</th><th>Tokens</th><th>Cost</th></tr></thead><tbody>
            {runs.map((run) => <tr key={run.run_id}><td><code>{run.run_id.slice(0, 12)}</code></td><td>{run.endpoint}</td><td><StatePill state={run.status} /></td><td>{run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}</td><td>{run.total_tokens === null ? "Unknown" : run.total_tokens}</td><td>{run.cost_status}</td></tr>)}
          </tbody></table></div>
        ) : error ? (
          <div className="empty-state"><h3>Execution history unavailable</h3><p>{error}</p></div>
        ) : (
          <div className="empty-state"><h3>No execution history</h3><p>Persisted runs will appear after backend operations.</p></div>
        )}
      </Panel>
    </div>
  );
}

const benchmarkPipelines: BenchmarkPipeline[] = [
  "fixed_lightweight",
  "fixed_advanced",
  "adaptive",
];

const benchmarkPipelineLabels: Record<BenchmarkPipeline, string> = {
  fixed_lightweight: "Fixed lightweight",
  fixed_advanced: "Fixed advanced",
  adaptive: "NeuroRoute adaptive",
};

const benchmarkTerminalStatuses = new Set<BenchmarkSessionStatus>([
  "completed",
  "cancelled",
  "failed",
  "resource_limit",
  "quota_exhausted",
]);

const benchmarkCategoryLabels: Record<string, string> = {
  arithmetic: "Arithmetic",
  factual: "Factual",
  document: "Document grounded",
  compound: "Compound reasoning",
  json: "JSON output",
  vision: "Vision",
};

const defaultBenchmarkConfiguration: BenchmarkConfigurationDTO = {
  suite: "smoke",
  dataset_version: "1.0.0",
  max_model_calls: 23,
  max_execution_seconds: 900,
  case_timeout_seconds: 90,
  max_provider_attempts: 2,
  pacing_seconds: 0,
  optimization_preference: "balanced",
};

function benchmarkOutcome(result: BenchmarkResultDTO): string {
  if (result.status === "unsupported") return "Unsupported";
  if (result.status === "partial" || result.status === "insufficient_evidence") return "Partial";
  if (result.status !== "completed") return "Failed";
  return result.grade.passed ? "Correct" : "Incorrect";
}

function benchmarkNumber(value: number | null | undefined, suffix = ""): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? "Unavailable"
    : `${new Intl.NumberFormat().format(value)}${suffix}`;
}

function elapsedLabel(milliseconds: number): string {
  if (!Number.isFinite(milliseconds) || milliseconds < 0) return "Unavailable";
  const seconds = Math.floor(milliseconds / 1000);
  const minutes = Math.floor(seconds / 60);
  return minutes ? `${minutes}m ${String(seconds % 60).padStart(2, "0")}s` : `${seconds}s`;
}

function aggregateNumber(
  rows: BenchmarkResultDTO[],
  read: (result: BenchmarkResultDTO) => number | null,
  zeroWhenNoCalls = false,
): { total: number; reported: number; unknown: number; notApplicable: number } {
  let total = 0;
  let reported = 0;
  let unknown = 0;
  let notApplicable = 0;
  for (const row of rows) {
    const value = read(row);
    if (value !== null) {
      total += value;
      reported += 1;
    } else if (zeroWhenNoCalls && row.status === "completed" && row.logical_model_calls === 0) {
      reported += 1;
    } else if (
      zeroWhenNoCalls
      && row.status === "unsupported"
      && row.logical_model_calls === 0
      && row.cost_status === "not_applicable"
    ) {
      notApplicable += 1;
    } else {
      unknown += 1;
    }
  }
  return { total, reported, unknown, notApplicable };
}

function BenchmarkBars({ title, values, suffix = "" }: {
  title: string;
  values: Array<{ label: string; value: number | null; detail: string; tone?: string }>;
  suffix?: string;
}) {
  const max = Math.max(1, ...values.flatMap((item) => item.value === null ? [] : [item.value]));
  const hasMeasurements = values.some((item) => item.value !== null);
  return (
    <Panel title={title} className="benchmark-chart-panel">
      {hasMeasurements ? (
        <div className="benchmark-bars" role="img" aria-label={`${title} using matched benchmark cases`}>
          {values.map((item) => (
            <div className="benchmark-bar-row" key={item.label}>
              <span className="benchmark-bar-label">{item.label}</span>
              <div className="benchmark-bar-track">
                <span
                  className={`benchmark-bar-fill${item.tone ? ` benchmark-bar-fill--${item.tone}` : ""}`}
                  style={{ width: item.value === null ? "0%" : `${Math.max(1, item.value / max * 100)}%` } satisfies CSSProperties}
                />
              </div>
              <strong>{item.value === null ? "Unavailable" : `${benchmarkNumber(item.value)}${suffix}`}</strong>
              <small>{item.detail}</small>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state"><h3>No comparable measurements</h3><p>Charts remain empty until all three pipelines have recorded the same cases.</p></div>
      )}
    </Panel>
  );
}

function BenchmarksPage() {
  const [datasets, setDatasets] = useState<BenchmarkDatasetDTO[]>([]);
  const [sessions, setSessions] = useState<BenchmarkSessionDTO[]>([]);
  const [selectedSuite, setSelectedSuite] = useState<"smoke" | "full">("smoke");
  const [configuration, setConfiguration] = useState<BenchmarkConfigurationDTO>(defaultBenchmarkConfiguration);
  const [dryRun, setDryRun] = useState<BenchmarkDryRunDTO | null>(null);
  const [dryRunSignature, setDryRunSignature] = useState<string | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState("");
  const [session, setSession] = useState<BenchmarkSessionDTO | null>(null);
  const [results, setResults] = useState<BenchmarkResultDTO[]>([]);
  const [pageError, setPageError] = useState<string | null>(null);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [sessionPollRevision, setSessionPollRevision] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [datasetLoading, setDatasetLoading] = useState(true);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [dryRunLoading, setDryRunLoading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [canceling, setCanceling] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [confirmingStart, setConfirmingStart] = useState(false);
  const [startConfirmed, setStartConfirmed] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [pipelineFilter, setPipelineFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [outcomeFilter, setOutcomeFilter] = useState("all");
  const [inspectedResult, setInspectedResult] = useState<BenchmarkResultDTO | null>(null);
  const startLock = useRef(false);

  const dataset = datasets.find((item) => item.suite === selectedSuite);
  const requestConfiguration: BenchmarkConfigurationDTO = {
    ...configuration,
    suite: selectedSuite,
    dataset_version: dataset?.version ?? configuration.dataset_version,
  };
  const requestSignature = JSON.stringify(requestConfiguration);
  const estimateIsCurrent = dryRun !== null && dryRunSignature === requestSignature;

  useEffect(() => {
    const controller = new AbortController();
    void fetchBenchmarkDatasets(controller.signal).then((value) => {
      setDatasets(value);
      if (!value.some((item) => item.suite === selectedSuite) && value[0]) {
        setSelectedSuite(value[0].suite);
      }
      setDatasetLoading(false);
    }).catch((error: unknown) => {
      if (!isRequestAbortError(error)) {
        setPageError(error instanceof Error ? error.message : "Benchmark datasets could not be loaded.");
        setDatasetLoading(false);
      }
    });
    void fetchBenchmarkSessions(100, 0, controller.signal).then((value) => {
      setSessions(value.sessions);
      if (value.sessions[0]) setSelectedSessionId((current) => current || value.sessions[0].session_id);
    }).catch((error: unknown) => {
      if (!isRequestAbortError(error)) {
        setPageError(error instanceof Error ? error.message : "Previous sessions could not be loaded.");
      }
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedSessionId) {
      setSession(null);
      setResults([]);
      setSessionLoading(false);
      return;
    }
    let disposed = false;
    let timer: number | undefined;
    let failureCount = 0;
    let firstLoad = true;
    const controller = new AbortController();
    setSessionLoading(true);
    setSessionError(null);
    const refresh = async () => {
      let shouldContinue = true;
      try {
        const latest = await fetchBenchmarkSession(selectedSessionId, controller.signal);
        if (disposed) return;
        setSession(latest);
        shouldContinue = !benchmarkTerminalStatuses.has(latest.status);
        if (firstLoad) {
          setSelectedSuite(latest.suite);
          const stored = latest.configuration;
          const preference = stored.optimization_preference;
          setConfiguration({
            suite: latest.suite,
            dataset_version: latest.dataset_version,
            max_model_calls: typeof stored.max_model_calls === "number" ? stored.max_model_calls : defaultBenchmarkConfiguration.max_model_calls,
            max_execution_seconds: typeof stored.max_execution_seconds === "number" ? stored.max_execution_seconds : defaultBenchmarkConfiguration.max_execution_seconds,
            case_timeout_seconds: typeof stored.case_timeout_seconds === "number" ? stored.case_timeout_seconds : defaultBenchmarkConfiguration.case_timeout_seconds,
            max_provider_attempts: typeof stored.max_provider_attempts === "number" ? stored.max_provider_attempts : defaultBenchmarkConfiguration.max_provider_attempts,
            pacing_seconds: typeof stored.pacing_seconds === "number" ? stored.pacing_seconds : defaultBenchmarkConfiguration.pacing_seconds,
            optimization_preference: preference === "speed" || preference === "cost_efficiency" || preference === "reliability" ? preference : "balanced",
          });
          setDryRun(null);
          setDryRunSignature(null);
        }
        const latestResults = await fetchBenchmarkResults(selectedSessionId, controller.signal);
        if (disposed) return;
        setResults(latestResults);
        setSessionError(null);
        failureCount = 0;
      } catch (error) {
        if (!isRequestAbortError(error) && !disposed) {
          setSessionError(error instanceof Error ? error.message : "Session refresh failed.");
        }
        failureCount += 1;
        if (failureCount >= 5) {
          shouldContinue = false;
          if (!disposed) setSessionError((current) => current ?? "Automatic refresh paused after repeated errors. Select the session again or refresh the session list to retry.");
        }
      } finally {
        firstLoad = false;
        if (!disposed) setSessionLoading(false);
        if (!disposed && shouldContinue) {
          const delay = Math.min(8000, 1800 * 2 ** Math.min(failureCount, 2));
          timer = window.setTimeout(() => void refresh(), delay);
        }
      }
    };
    void refresh();
    return () => {
      disposed = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller.abort();
    };
  }, [selectedSessionId, sessionPollRevision]);

  const updateConfiguration = (patch: Partial<BenchmarkConfigurationDTO>) => {
    setConfiguration((current) => ({ ...current, ...patch }));
    setDryRun(null);
    setDryRunSignature(null);
    setConfirmingStart(false);
    setStartConfirmed(false);
  };

  const runDryRun = async () => {
    setDryRunLoading(true);
    setPageError(null);
    try {
      const estimate = await dryRunBenchmark(requestConfiguration);
      setDryRun(estimate);
      setDryRunSignature(requestSignature);
      setNotice("Dry run complete. No provider requests were made.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Dry run failed.");
      setDryRun(null);
      setDryRunSignature(null);
    } finally {
      setDryRunLoading(false);
    }
  };

  const startRealBenchmark = async () => {
    if (startLock.current || starting || !startConfirmed || !estimateIsCurrent) return;
    startLock.current = true;
    setStarting(true);
    setPageError(null);
    setNotice(null);
    try {
      const created = await startBenchmark(requestConfiguration);
      setSessions((current) => [created, ...current.filter((item) => item.session_id !== created.session_id)]);
      setSession(created);
      setResults([]);
      setSelectedSessionId(created.session_id);
      setConfirmingStart(false);
      setStartConfirmed(false);
      setNotice("Benchmark started. This confirmed action may send real provider requests.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Benchmark could not be started.");
    } finally {
      startLock.current = false;
      setStarting(false);
    }
  };

  const cancelCurrentBenchmark = async () => {
    if (!session || canceling) return;
    setCanceling(true);
    setPageError(null);
    try {
      const updated = await cancelBenchmark(session.session_id);
      setSession(updated);
      setNotice("Cancellation requested. The bounded in-flight case will finish before the runner stops.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Cancellation request failed.");
    } finally {
      setCanceling(false);
    }
  };

  const resumeCurrentBenchmark = async () => {
    if (!session || resuming) return;
    setResuming(true);
    setPageError(null);
    try {
      const updated = await resumeBenchmark(session.session_id, {
        max_model_calls: configuration.max_model_calls,
        max_execution_seconds: configuration.max_execution_seconds,
      });
      setSession(updated);
      setNotice("Resume requested. Previously persisted case/pipeline pairs will not be rerun.");
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Benchmark could not be resumed.");
    } finally {
      setResuming(false);
    }
  };

  const actualCalls = aggregateNumber(results, (row) => row.logical_model_calls);
  const actualAttempts = aggregateNumber(
    results,
    (row) => row.http_attempts,
    true,
  );
  const reservedCalls = results.reduce((sum, row) => sum + row.budget_model_calls_reserved, 0);
  const seenCaseIds = Array.from(new Set(results.map((row) => row.case_id)));
  const allRecordedCaseIds = seenCaseIds.filter((caseId) =>
    benchmarkPipelines.every((pipeline) =>
      results.some((row) => row.case_id === caseId && row.pipeline === pipeline),
    ),
  );
  const unsupportedModalityCaseIds = allRecordedCaseIds.filter((caseId) =>
    results.some((row) => row.case_id === caseId && row.status === "unsupported"),
  );
  const matchedCaseIds = allRecordedCaseIds.filter(
    (caseId) => !unsupportedModalityCaseIds.includes(caseId),
  );
  const unmatchedCount = seenCaseIds.length - allRecordedCaseIds.length;
  const matchedRows = results.filter((row) => matchedCaseIds.includes(row.case_id));
  const unsupportedModalityRows = results.filter((row) =>
    unsupportedModalityCaseIds.includes(row.case_id),
  );
  const rowsForPipeline = (pipeline: BenchmarkPipeline) =>
    matchedRows.filter((row) => row.pipeline === pipeline);
  const commonCount = matchedCaseIds.length;
  const failedPairCount = results.filter(
    (row) => row.status === "failed" || row.status === "budget_exhausted",
  ).length;
  const completedPairCount = results.filter((row) => row.status === "completed").length;
  const unsupportedPairCount = results.filter((row) => row.status === "unsupported").length;
  const hasUnreachableProviderError = results.some(
    (row) => row.error_category === "unreachable",
  );
  const matchedCategories = Array.from(new Set(
    matchedRows.map((row) => row.category),
  )).sort((left, right) => left.localeCompare(right));
  const filteredResults = results.filter((row) => {
    const query = searchText.trim().toLowerCase();
    const matchesText = !query
      || row.case_id.toLowerCase().includes(query)
      || (row.answer ?? "").toLowerCase().includes(query)
      || (row.error_message ?? "").toLowerCase().includes(query);
    return matchesText
      && (pipelineFilter === "all" || row.pipeline === pipelineFilter)
      && (categoryFilter === "all" || row.category === categoryFilter)
      && (outcomeFilter === "all" || benchmarkOutcome(row).toLowerCase() === outcomeFilter);
  });

  const metricRows = benchmarkPipelines.map((pipeline) => {
    const rows = rowsForPipeline(pipeline);
    const passed = rows.filter((row) => row.grade.passed).length;
    const completed = rows.filter((row) => row.status === "completed").length;
    const latencies = rows
      .filter((row) => row.status === "completed" && row.latency_ms !== null)
      .map((row) => row.latency_ms as number)
      .sort((left, right) => left - right);
    const p95Index = Math.max(0, Math.ceil(0.95 * latencies.length) - 1);
    const tokenInputs = aggregateNumber(rows, (row) => row.input_tokens, true);
    const tokenOutputs = aggregateNumber(rows, (row) => row.output_tokens, true);
    const tokenThinking = aggregateNumber(rows, (row) => row.thinking_tokens, true);
    const tokenTotal = aggregateNumber(rows, (row) => row.provider_total_tokens, true);
    const calls = aggregateNumber(rows, (row) => row.logical_model_calls);
    const attempts = aggregateNumber(rows, (row) => row.http_attempts, true);
    const escalations = aggregateNumber(rows, (row) => row.escalations, true);
    const modelCallTotal = rows.length > 0 && calls.unknown === 0 ? calls.total : null;
    const allCallsKnown = calls.unknown === 0;
    const pricedCalls = rows.reduce((sum, row) => {
      const callCount = row.logical_model_calls ?? 0;
      if (
        callCount <= 0
        || row.status !== "completed"
        || row.cost_status === "unknown"
        || row.cost_status === "not_applicable"
      ) {
        return sum;
      }
      return row.actual_billed_cost_usd !== null || row.estimated_equivalent_cost_usd !== null
        ? sum + callCount
        : sum;
    }, 0);
    const costCoverage = allCallsKnown && modelCallTotal !== null && modelCallTotal > 0
      ? pricedCalls / modelCallTotal
      : null;
    const costStatuses = Array.from(
      new Set(
        rows.map((row) =>
          row.cost_status === "free_tier"
            ? "free_tier (configured assumption)"
            : row.cost_status,
        ),
      ),
    );
    const showSum = (value: { total: number; reported: number; unknown: number; notApplicable: number }) =>
      !rows.length
        ? "Unavailable"
        : value.unknown
        ? `${value.reported ? `${benchmarkNumber(value.total)} known` : "Unavailable"} · ${value.reported}/${rows.length} reported`
        : value.reported === 0 && value.notApplicable > 0
        ? "Not applicable"
        : value.notApplicable > 0
        ? `${benchmarkNumber(value.total)} · ${value.notApplicable} not applicable`
        : benchmarkNumber(value.total);
    return {
      pipeline,
      rows,
      accuracy: commonCount ? `${passed}/${commonCount} · ${Math.round(passed / commonCount * 100)}%` : "—",
      completion: commonCount ? `${completed}/${commonCount} · ${Math.round(completed / commonCount * 100)}%` : "—",
      median: latencies.length ? benchmarkNumber(latencies.length % 2 ? latencies[(latencies.length - 1) / 2] : (latencies[latencies.length / 2 - 1] + latencies[latencies.length / 2]) / 2, " ms") : "Unavailable",
      p95: latencies.length ? benchmarkNumber(latencies[p95Index], " ms") : "Unavailable",
      latencyCoverage: `${latencies.length}/${rows.length} completed`,
      calls: !rows.length ? "Unavailable" : allCallsKnown ? benchmarkNumber(calls.total) : `${benchmarkNumber(calls.total)} known · ${calls.unknown} unknown`,
      attempts: !rows.length ? "Unavailable" : attempts.unknown ? `${benchmarkNumber(attempts.total)} known · ${attempts.unknown} unknown` : benchmarkNumber(attempts.total),
      inputTokens: showSum(tokenInputs),
      outputTokens: showSum(tokenOutputs),
      thinkingTokens: showSum(tokenThinking),
      totalTokens: showSum(tokenTotal),
      escalations: !rows.length ? "Unavailable" : escalations.unknown ? `${benchmarkNumber(escalations.total)} known · ${escalations.unknown} unknown` : benchmarkNumber(escalations.total),
      costCoverage: costCoverage === null ? "Unavailable" : `${Math.round(costCoverage * 100)}% · ${pricedCalls}/${modelCallTotal} calls`,
      costStatuses: costStatuses.length ? costStatuses.join(", ") : "Unavailable",
      accuracyValue: commonCount ? passed / commonCount * 100 : null,
      medianValue: latencies.length ? (latencies.length % 2 ? latencies[(latencies.length - 1) / 2] : (latencies[latencies.length / 2 - 1] + latencies[latencies.length / 2]) / 2) : null,
      p95Value: latencies.length ? latencies[p95Index] : null,
      callsValue: modelCallTotal,
      tokenValue: rows.length > 0 && tokenTotal.unknown === 0 && tokenTotal.reported > 0 ? tokenTotal.total : null,
      tokenReportedCount: tokenTotal.reported,
      passed,
      completed,
    };
  });

  const overallRows = benchmarkPipelines.map((pipeline) => {
    const pRows = results.filter(
      (row) => allRecordedCaseIds.includes(row.case_id) && row.pipeline === pipeline,
    );
    const totalCases = allRecordedCaseIds.length;
    const passed = pRows.filter((row) => row.grade.passed).length;
    const completed = pRows.filter((row) => row.status === "completed").length;
    const unsupported = pRows.filter((row) => row.status === "unsupported").length;
    return { pipeline, totalCases, passed, completed, unsupported };
  });

  const lightMetrics = metricRows.find((row) => row.pipeline === "fixed_lightweight");
  const advMetrics = metricRows.find((row) => row.pipeline === "fixed_advanced");
  const adaptiveMetrics = metricRows.find((row) => row.pipeline === "adaptive");
  const tradeoffSummaryParts: string[] = [];
  if (adaptiveMetrics && commonCount > 0) {
    if (
      adaptiveMetrics.medianValue !== null
      && ((lightMetrics?.medianValue !== null && lightMetrics?.medianValue !== undefined && adaptiveMetrics.medianValue > lightMetrics.medianValue)
        || (advMetrics?.medianValue !== null && advMetrics?.medianValue !== undefined && adaptiveMetrics.medianValue > advMetrics.medianValue))
    ) {
      tradeoffSummaryParts.push(
        `Matched-case median latency for NeuroRoute adaptive (${benchmarkNumber(adaptiveMetrics.medianValue, " ms")}) was slower than fixed baselines (${benchmarkNumber(lightMetrics?.medianValue, " ms")} lightweight, ${benchmarkNumber(advMetrics?.medianValue, " ms")} advanced).`,
      );
    }
    if (
      adaptiveMetrics.tokenValue !== null
      && ((lightMetrics?.tokenValue !== null && lightMetrics?.tokenValue !== undefined && adaptiveMetrics.tokenValue > lightMetrics.tokenValue)
        || (advMetrics?.tokenValue !== null && advMetrics?.tokenValue !== undefined && adaptiveMetrics.tokenValue > advMetrics.tokenValue))
    ) {
      tradeoffSummaryParts.push(
        `Adaptive consumed ${benchmarkNumber(adaptiveMetrics.tokenValue)} matched tokens across ${adaptiveMetrics.calls} logical calls due to verification/escalation steps.`,
      );
    }
  }

  const isActive = session !== null && (session.status === "queued" || session.status === "running");
  const resumeDisallowed = session?.status === "quota_exhausted"
    || (session?.status === "failed" && /429|quota/i.test(session.error_message ?? ""));
  const canResume = session !== null
    && ["cancelled", "resource_limit", "failed"].includes(session.status)
    && !resumeDisallowed;
  const remainingPairs = session ? Math.max(0, session.progress_total - session.progress_completed) : 0;
  const progressPercent = session && session.progress_total
    ? Math.min(100, session.progress_completed / session.progress_total * 100)
    : 0;
  const outcomeOptions = ["Correct", "Incorrect", "Partial", "Unsupported", "Failed"];

  const refreshSessions = async () => {
    try {
      const latest = await fetchBenchmarkSessions(100, 0);
      setSessions(latest.sessions);
    } catch (error) {
      setPageError(error instanceof Error ? error.message : "Previous sessions could not be refreshed.");
    }
  };

  return (
    <div className="page-stack benchmark-lab">
      <PageIntro
        eyebrow="PERFORMANCE EVALUATION · PHASE 5A"
        title="Benchmark Lab"
        description="Evaluate fixed model baselines against NeuroRoute using versioned cases and actual recorded telemetry."
        action={<span className="preview-flag"><span className="preview-flag__dot" />NO AUTO-RUN</span>}
      />
      {pageError ? <div className="inline-notice inline-notice--warning" role="alert"><CircleAlert aria-hidden="true" />{pageError}</div> : null}
      {notice ? <div className="inline-notice inline-notice--success" role="status">{notice}</div> : null}

      <Panel title="Dataset and resource configuration" subtitle="A dry run estimates demand without contacting model providers.">
        <div className="benchmark-config-grid">
          <label className="form-field"><span>Evaluation dataset</span>
            <select className="select-control" aria-label="Evaluation dataset" value={selectedSuite} onChange={(event) => {
              const suite = event.target.value as "smoke" | "full";
              setSelectedSuite(suite);
              updateConfiguration({ suite, dataset_version: datasets.find((item) => item.suite === suite)?.version ?? "1.0.0" });
            }}>
              {datasets.map((item) => <option value={item.suite} key={item.dataset_id}>{item.suite === "smoke" ? "Smoke · 6 cases" : "Full · 20 cases"} · v{item.version}</option>)}
              {!datasets.length ? <option value="smoke">{datasetLoading ? "Loading datasets…" : "Smoke · 6 cases"}</option> : null}
            </select>
          </label>
          <label className="form-field"><span>Maximum logical model calls</span><input aria-label="Maximum logical model calls" type="number" min={1} max={500} value={configuration.max_model_calls} onChange={(event) => updateConfiguration({ max_model_calls: Math.min(500, Math.max(1, Number(event.target.value))) })} /></label>
          <label className="form-field"><span>Maximum execution duration</span><input aria-label="Maximum execution duration" type="number" min={1} max={3600} value={configuration.max_execution_seconds} onChange={(event) => updateConfiguration({ max_execution_seconds: Math.min(3600, Math.max(1, Number(event.target.value))) })} /></label>
          <label className="form-field"><span>HTTP attempts per model call</span><input aria-label="HTTP attempts per model call" type="number" min={1} max={4} value={configuration.max_provider_attempts} onChange={(event) => updateConfiguration({ max_provider_attempts: Math.min(4, Math.max(1, Number(event.target.value))) })} /></label>
          <label className="form-field"><span>Case timeout (seconds)</span><input aria-label="Case timeout seconds" type="number" min={2} max={120} value={configuration.case_timeout_seconds} onChange={(event) => updateConfiguration({ case_timeout_seconds: Math.min(120, Math.max(2, Number(event.target.value))) })} /></label>
          <label className="form-field"><span>Pacing between pairs (seconds)</span><input aria-label="Pacing between pairs" type="number" min={0} max={60} step={0.5} value={configuration.pacing_seconds} onChange={(event) => updateConfiguration({ pacing_seconds: Math.min(60, Math.max(0, Number(event.target.value))) })} /></label>
          <label className="form-field"><span>Adaptive routing preference</span>
            <select className="select-control" aria-label="Adaptive routing preference" value={configuration.optimization_preference} onChange={(event) => updateConfiguration({ optimization_preference: event.target.value as OptimizationPreference })}>
              <option value="balanced">Balanced</option><option value="speed">Speed</option><option value="cost_efficiency">Cost efficiency</option><option value="reliability">Reliability</option>
            </select>
          </label>
          <div className="benchmark-config-actions">
            <button type="button" className="button-like" onClick={() => void runDryRun()} disabled={dryRunLoading || datasetLoading || !dataset}>
              {dryRunLoading ? <span className="button-spinner" /> : <RefreshCw aria-hidden="true" />}
              {dryRunLoading ? "Estimating…" : "Run dry run"}
            </button>
            <button type="button" className="run-button" disabled={!estimateIsCurrent || starting || isActive} onClick={() => { setConfirmingStart(true); setStartConfirmed(false); }}>
              <Play aria-hidden="true" />Review benchmark start
            </button>
          </div>
        </div>
        {dataset ? (
          <div className="benchmark-category-strip" aria-label="Dataset category breakdown">
            <span className="eyebrow">{dataset.dataset_id} · {dataset.case_count} cases</span>
            {Object.entries(dataset.category_counts).map(([category, count]) => (
              <span className="benchmark-category-chip" key={category}>{benchmarkCategoryLabels[category] ?? category}<strong>{count}</strong></span>
            ))}
          </div>
        ) : <div className="empty-state"><h3>{datasetLoading ? "Loading benchmark datasets" : "Dataset metadata unavailable"}</h3><p>{datasetLoading ? "The dataset list is requested once when this page opens." : "Check the backend connection and refresh the page."}</p></div>}
        {dryRun ? (
          <div className="benchmark-estimate" aria-label="Dry-run estimate">
            <div className="benchmark-estimate__totals">
              <MetricTile label="Estimated logical calls" value={benchmarkNumber(dryRun.estimated_model_calls)} detail="Planning estimate only" tone="cyan" />
              <MetricTile label="Maximum permitted calls" value={benchmarkNumber(dryRun.maximum_permitted_model_calls)} detail="Enforced session cap" tone="violet" />
              <MetricTile label="Execution pairs" value={benchmarkNumber(dryRun.execution_pairs)} detail={`${dryRun.case_count} cases × 3 pipelines`} />
            </div>
            {!dryRun.no_provider_requests_made ? <div className="inline-notice inline-notice--warning" role="alert">The backend did not confirm a provider-free dry run. Starting is disabled.</div> : null}
            <div className="table-scroll"><table className="data-table benchmark-estimate-table">
              <thead><tr><th>Pipeline</th><th>Provider / model</th><th>Configured</th><th>Estimated calls</th><th>Unsupported cases</th></tr></thead>
              <tbody>{dryRun.pipelines.map((item) => <tr key={item.pipeline}>
                <td>{benchmarkPipelineLabels[item.pipeline]}</td>
                <td>{item.model_provider && item.model_id ? `${item.model_provider} · ${item.model_id}` : "Multiple adaptive slots"}</td>
                <td>{item.model_configured === null ? "Per-slot configuration" : item.model_configured ? "Yes" : "No"}</td>
                <td>{item.estimated_model_calls}</td>
                <td>{item.unsupported_cases.length ? item.unsupported_cases.join(", ") : "None"}</td>
              </tr>)}</tbody>
            </table></div>
            <p className="benchmark-estimate-note">{dryRun.estimate_methodology}</p>
          </div>
        ) : <div className="empty-state benchmark-dryrun-empty"><h3>No dry-run estimate yet</h3><p>Choose the suite and resource limits, then run a provider-free estimate. No benchmark starts automatically.</p></div>}
        {confirmingStart ? (
          <div className="benchmark-confirmation" role="group" aria-label="Confirm real benchmark">
            <div><strong>Real provider requests may be sent.</strong><p>This starts a live benchmark against configured model providers. It may consume quota or incur cost. Estimated calls: {dryRun?.estimated_model_calls ?? "Unavailable"}; maximum permitted: {dryRun?.maximum_permitted_model_calls ?? "Unavailable"}.</p></div>
            <label><input type="checkbox" checked={startConfirmed} onChange={(event) => setStartConfirmed(event.target.checked)} />I understand this action can send real model requests.</label>
            <div className="benchmark-toolbar__actions">
              <button type="button" className="button-like" onClick={() => { setConfirmingStart(false); setStartConfirmed(false); }}>Back</button>
              <button type="button" className="run-button" disabled={!startConfirmed || !estimateIsCurrent || !dryRun?.no_provider_requests_made || starting} onClick={() => void startRealBenchmark()}>
                {starting ? <span className="button-spinner" /> : <Play aria-hidden="true" />}{starting ? "Starting…" : "Start real benchmark"}
              </button>
            </div>
          </div>
        ) : null}
      </Panel>

      <Panel title="Previous benchmark sessions" subtitle={`${sessions.length} persisted session${sessions.length === 1 ? "" : "s"} stored separately from inference history (preserving historical outage and live runs).`} action={<button type="button" className="icon-button" aria-label="Refresh previous sessions" onClick={() => void refreshSessions()}><RefreshCw aria-hidden="true" /></button>}>
        <label className="form-field benchmark-session-select"><span>Select a session</span>
          <select className="select-control" aria-label="Previous benchmark session" value={selectedSessionId} onChange={(event) => { setSelectedSessionId(event.target.value); setSession(null); setResults([]); setSessionError(null); }}>
            <option value="">No session selected</option>
            {sessions.map((item) => <option value={item.session_id} key={item.session_id}>{item.suite} · {item.status} · {new Date(item.created_at).toLocaleString()} · {item.session_id.slice(0, 8)}</option>)}
          </select>
        </label>
        {sessionError ? <div className="inline-notice inline-notice--warning" role="alert">{sessionError}<button type="button" className="button-like benchmark-inspect-button" onClick={() => setSessionPollRevision((value) => value + 1)}>Retry session updates</button></div> : null}
        {session ? (
          <div className="benchmark-session">
            <div className="benchmark-session__top">
              <div><span className="eyebrow">SESSION ID</span><code>{session.session_id}</code><small>{session.dataset_id} · v{session.dataset_version} · {session.suite}</small></div>
              <StatePill state={session.status} />
            </div>
            <div className="benchmark-progress"><div className="benchmark-progress__copy"><strong>{session.progress_completed}/{session.progress_total} pairs</strong><span>{remainingPairs} remaining</span></div><div className="benchmark-progress__track" role="progressbar" aria-label="Benchmark progress" aria-valuenow={session.progress_completed} aria-valuemin={0} aria-valuemax={session.progress_total}><span style={{ width: `${progressPercent}%` }} /></div></div>
            <div className="benchmark-session-metrics">
              <MetricTile label="Actual logical model calls" value={actualCalls.unknown ? `${actualCalls.total} + ?` : benchmarkNumber(actualCalls.total)} detail={`${actualCalls.reported}/${results.length} results reported`} />
              <MetricTile label="HTTP attempts" value={actualAttempts.unknown ? `${actualAttempts.total} + ?` : benchmarkNumber(actualAttempts.total)} detail="Recorded adapter attempts" tone="cyan" />
              <MetricTile label="Reserved call budget" value={`${reservedCalls}/${session.maximum_model_calls}`} detail="Actual calls shown separately" tone="violet" />
              <MetricTile label="Elapsed duration" value={elapsedLabel(session.elapsed_execution_ms)} detail="Monotonic session clock" />
            </div>
            <div className="benchmark-current-step">
              <span>Current pipeline</span><strong>{session.current_pipeline ? benchmarkPipelineLabels[session.current_pipeline] : "Not currently reported"}</strong>
              <span>Current case</span><strong>{session.current_case_id ?? "Not currently reported"}</strong>
            </div>
            {session.status === "quota_exhausted" ? <div className="inline-notice inline-notice--warning" role="alert"><CircleAlert aria-hidden="true" />Provider quota/rate limit reached. No automatic retry or resume is available.</div> : null}
            {session.status === "completed" && failedPairCount > 0 ? (
              <div className="inline-notice inline-notice--warning" role="alert">
                <CircleAlert aria-hidden="true" />
                Session execution finished ({completedPairCount} completed, {failedPairCount} failed, {unsupportedPairCount} unsupported). A completed session indicates all scheduled pairs finished, not that provider inference succeeded.
                {hasUnreachableProviderError ? " Provider connectivity/DNS failure affected external model requests (provider-outage run)." : ""}
              </div>
            ) : null}
            {session.error_message ? <div className="inline-notice inline-notice--warning" role="alert">{session.error_message}</div> : null}
            <div className="benchmark-toolbar__actions">
              {isActive ? <button type="button" className="button-like button-like--danger" disabled={canceling} onClick={() => void cancelCurrentBenchmark()}>{canceling ? <span className="button-spinner" /> : <Square aria-hidden="true" />}{canceling ? "Requesting…" : "Cancel at safe boundary"}</button> : null}
              {canResume ? <button type="button" className="button-like" disabled={resuming || configuration.max_model_calls < reservedCalls} onClick={() => void resumeCurrentBenchmark()}>{resuming ? <span className="button-spinner" /> : <RotateCcw aria-hidden="true" />}{resuming ? "Resuming…" : "Resume session"}</button> : null}
              {results.length ? <><a className="button-like" href={getBenchmarkExportUrl(session.session_id, "json")} download><Download aria-hidden="true" />Export JSON</a><a className="button-like" href={getBenchmarkExportUrl(session.session_id, "csv")} download><Download aria-hidden="true" />Export CSV</a></> : null}
            </div>
            {results.some((item) => item.error_category || item.status === "unsupported") ? (
              <div className="benchmark-provider-errors">
                <strong>Provider and execution notices</strong>
                {results.filter((item) => item.error_category || item.status === "unsupported").slice(0, 5).map((item) => <p key={item.result_id}><StatePill state={item.status} /> {item.case_id} · {benchmarkPipelineLabels[item.pipeline]} · {item.error_message ?? item.error_category ?? "Unsupported modality"}</p>)}
              </div>
            ) : null}
          </div>
        ) : selectedSessionId ? (
          <div className="empty-state"><h3>{sessionLoading ? "Loading session results" : "Session data unavailable"}</h3><p>{sessionLoading ? "Progress and persisted results load from the benchmark API." : "Refresh the session list or verify backend connectivity."}</p></div>
        ) : (
          <div className="empty-state"><h3>No benchmark session selected</h3><p>Run a dry run to inspect resource estimates. A real session is created only after the explicit confirmation above.</p></div>
        )}
      </Panel>

      <Panel title="Three-pipeline comparison" subtitle={commonCount ? `Matched supported cohort: ${commonCount} case${commonCount === 1 ? "" : "s"} supported across all three pipelines${unsupportedModalityCaseIds.length ? ` · ${unsupportedModalityCaseIds.length} unsupported-modality case reported separately` : ""}${unmatchedCount ? ` · ${unmatchedCount} unmatched case IDs excluded` : ""}.` : "Only cases supported and recorded across all three pipelines are compared."}>
        {commonCount ? (
          <div className="benchmark-comparison-table-wrap">
            <table className="data-table benchmark-comparison-table">
              <thead><tr><th>Measured metric</th>{metricRows.map((item) => <th key={item.pipeline}>{benchmarkPipelineLabels[item.pipeline]}<small>N={item.rows.length}</small></th>)}</tr></thead>
              <tbody>
                <tr><th>Correctness</th>{metricRows.map((item) => <td key={item.pipeline}>{item.accuracy}</td>)}</tr>
                <tr><th>Task completion</th>{metricRows.map((item) => <td key={item.pipeline}>{item.completion}</td>)}</tr>
                <tr><th>Completed-case median latency</th>{metricRows.map((item) => <td key={item.pipeline}>{item.median}<small>{item.latencyCoverage}</small></td>)}</tr>
                <tr><th>Completed-case P95 latency</th>{metricRows.map((item) => <td key={item.pipeline}>{item.p95}<small>{item.latencyCoverage}</small></td>)}</tr>
                <tr><th>Logical model calls</th>{metricRows.map((item) => <td key={item.pipeline}>{item.calls}</td>)}</tr>
                <tr><th>Provider HTTP attempts</th>{metricRows.map((item) => <td key={item.pipeline}>{item.attempts}</td>)}</tr>
                <tr><th>Input tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.inputTokens}</td>)}</tr>
                <tr><th>Output tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.outputTokens}</td>)}</tr>
                <tr><th>Thinking tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.thinkingTokens}</td>)}</tr>
                <tr><th>Provider-reported total tokens</th>{metricRows.map((item) => <td key={item.pipeline}>{item.totalTokens}</td>)}</tr>
                <tr><th>Escalations</th>{metricRows.map((item) => <td key={item.pipeline}>{item.escalations}</td>)}</tr>
                <tr><th>Cost status / coverage</th>{metricRows.map((item) => <td key={item.pipeline}>{item.costStatuses}<small>{item.costCoverage}</small></td>)}</tr>
              </tbody>
            </table>
            <p className="benchmark-estimate-note">Accuracy and completion use the same matched-case denominator. Missing telemetry remains unavailable; zero-call deterministic completions count as 0 provider tokens; no percentage improvements or dollar savings are fabricated.</p>
            {tradeoffSummaryParts.length ? (
              <div className="inline-notice inline-notice--warning" role="status">
                <CircleAlert aria-hidden="true" />
                <span><strong>Measured trade-offs:</strong> {tradeoffSummaryParts.join(" ")}</span>
              </div>
            ) : null}
            {session && (session.suite === "smoke" || commonCount < 20) ? (
              <p className="benchmark-estimate-note">Small-sample limitation: matched comparison covers N={commonCount} case{commonCount === 1 ? "" : "s"}; evaluate on a full held-out suite before generalizing.</p>
            ) : null}
          </div>
        ) : <div className="empty-state"><h3>No matched benchmark results</h3><p>Comparison metrics and charts stay empty until the same case IDs have persisted results from all three pipelines.</p></div>}
      </Panel>

      <div className="benchmark-charts-grid">
        <BenchmarkBars title="Accuracy · matched cases" suffix="%" values={metricRows.map((item) => ({ label: benchmarkPipelineLabels[item.pipeline], value: item.accuracyValue, detail: `${item.passed}/${commonCount} correct`, tone: item.pipeline === "adaptive" ? "violet" : undefined }))} />
        <BenchmarkBars title="Completed-case latency · median and P95" suffix=" ms" values={metricRows.flatMap((item) => [
          { label: `${benchmarkPipelineLabels[item.pipeline]} · median`, value: item.medianValue, detail: item.latencyCoverage, tone: item.pipeline === "adaptive" ? "violet" : undefined },
          { label: `${benchmarkPipelineLabels[item.pipeline]} · P95`, value: item.p95Value, detail: item.latencyCoverage, tone: "cyan" },
        ])} />
        <BenchmarkBars title="Logical model calls" values={metricRows.map((item) => ({ label: benchmarkPipelineLabels[item.pipeline], value: item.callsValue, detail: `${item.rows.length} matched cases`, tone: item.pipeline === "adaptive" ? "violet" : undefined }))} />
        <BenchmarkBars title="Provider-reported total tokens" values={metricRows.map((item) => ({ label: benchmarkPipelineLabels[item.pipeline], value: item.tokenValue, detail: `${item.tokenReportedCount}/${item.rows.length} cases reported`, tone: item.pipeline === "adaptive" ? "violet" : undefined }))} />
      </div>

      {unsupportedModalityCaseIds.length ? (
        <Panel title="Adaptive-only modality coverage" subtitle="Cases unsupported by fixed text baselines are reported separately from matched comparisons alongside overall suite totals.">
          <div className="benchmark-outcome-distribution" aria-label="Overall suite modality summary">
            {overallRows.map((item) => (
              <div key={item.pipeline}>
                <strong>{benchmarkPipelineLabels[item.pipeline]} (N={item.totalCases} overall)</strong>
                <span>{item.passed}/{item.totalCases} correct ({item.totalCases ? Math.round(item.passed / item.totalCases * 100) : 0}%) · {item.completed}/{item.totalCases} complete · {item.unsupported} unsupported</span>
              </div>
            ))}
          </div>
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Case ID</th><th>Category</th><th>Fixed lightweight</th><th>Fixed advanced</th><th>NeuroRoute adaptive</th><th>Adaptive calls / latency</th></tr></thead>
            <tbody>{unsupportedModalityCaseIds.map((caseId) => {
              const rows = unsupportedModalityRows.filter((row) => row.case_id === caseId);
              const light = rows.find((row) => row.pipeline === "fixed_lightweight");
              const adv = rows.find((row) => row.pipeline === "fixed_advanced");
              const adapt = rows.find((row) => row.pipeline === "adaptive");
              return (
                <tr key={caseId}>
                  <td><code>{caseId}</code></td>
                  <td>{adapt ? (benchmarkCategoryLabels[adapt.category] ?? adapt.category) : "Vision"}</td>
                  <td><StatePill state={light ? benchmarkOutcome(light).toLowerCase() : "unsupported"} /></td>
                  <td><StatePill state={adv ? benchmarkOutcome(adv).toLowerCase() : "unsupported"} /></td>
                  <td><StatePill state={adapt ? benchmarkOutcome(adapt).toLowerCase() : "failed"} /></td>
                  <td>{adapt ? `${adapt.logical_model_calls ?? "Unknown"} calls · ${adapt.status === "completed" ? benchmarkNumber(adapt.latency_ms, " ms") : "No completed latency"}` : "Unavailable"}</td>
                </tr>
              );
            })}</tbody>
          </table></div>
        </Panel>
      ) : null}

      <Panel title="Task-category performance" subtitle="Grading and completion counts use only matched case IDs.">
        {commonCount ? <div className="table-scroll"><table className="data-table benchmark-category-table">
          <thead><tr><th>Category</th><th>Matched cases</th>{benchmarkPipelines.map((pipeline) => <th key={pipeline}>{benchmarkPipelineLabels[pipeline]} · correct / complete</th>)}</tr></thead>
          <tbody>{matchedCategories.map((category) => {
            const caseIds = matchedCaseIds.filter((caseId) => matchedRows.some((row) => row.case_id === caseId && row.category === category));
            return <tr key={category}><td>{benchmarkCategoryLabels[category] ?? category}</td><td>{caseIds.length}</td>{benchmarkPipelines.map((pipeline) => {
              const rows = caseIds.map((caseId) => matchedRows.find((row) => row.case_id === caseId && row.pipeline === pipeline)).filter((row): row is BenchmarkResultDTO => row !== undefined);
              return <td key={pipeline}>{rows.filter((row) => row.grade.passed).length}/{caseIds.length} correct · {rows.filter((row) => row.status === "completed").length}/{caseIds.length} complete</td>;
            })}</tr>;
          })}</tbody>
        </table></div> : <div className="empty-state"><h3>No category results yet</h3><p>Task-category comparisons appear after matched pipeline records exist.</p></div>}
        {commonCount ? <div className="benchmark-outcome-distribution">{metricRows.map((item) => {
          const unsupported = item.rows.filter((row) => row.status === "unsupported").length;
          const failed = item.rows.filter((row) => row.status === "failed" || row.status === "budget_exhausted").length;
          const partial = item.rows.filter((row) => row.status === "partial" || row.status === "insufficient_evidence").length;
          return <div key={item.pipeline}><strong>{benchmarkPipelineLabels[item.pipeline]}</strong><span>{item.completed} completed · {unsupported} unsupported · {partial} partial · {failed} failed</span></div>;
        })}</div> : null}
      </Panel>

      <Panel title="Per-case result explorer" subtitle={`${filteredResults.length} of ${results.length} persisted result records`} className="benchmark-results-panel">
        {results.length ? <>
          <div className="benchmark-case-filters">
            <label className="search-field"><Search aria-hidden="true" /><input aria-label="Search benchmark results" value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="Search case, answer, or error" /></label>
            <select className="select-control" aria-label="Filter by pipeline" value={pipelineFilter} onChange={(event) => setPipelineFilter(event.target.value)}><option value="all">All pipelines</option>{benchmarkPipelines.map((pipeline) => <option key={pipeline} value={pipeline}>{benchmarkPipelineLabels[pipeline]}</option>)}</select>
            <select className="select-control" aria-label="Filter by category" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}><option value="all">All categories</option>{Array.from(new Set(results.map((row) => row.category))).map((category) => <option key={category} value={category}>{benchmarkCategoryLabels[category] ?? category}</option>)}</select>
            <select className="select-control" aria-label="Filter by outcome" value={outcomeFilter} onChange={(event) => setOutcomeFilter(event.target.value)}><option value="all">All outcomes</option>{outcomeOptions.map((outcome) => <option key={outcome} value={outcome.toLowerCase()}>{outcome}</option>)}</select>
          </div>
          <div className="table-scroll benchmark-results-scroll"><table className="data-table benchmark-results-table">
            <thead><tr><th>Case ID</th><th>Category</th><th>Pipeline</th><th>Outcome</th><th>Expected answer</th><th>Actual response</th><th>Latency</th><th>Calls / tokens</th><th>Status / cost</th><th>Inspect</th></tr></thead>
            <tbody>{filteredResults.map((row) => <tr key={row.result_id}>
              <td><code>{row.case_id}</code></td><td>{benchmarkCategoryLabels[row.category] ?? row.category}</td><td>{benchmarkPipelineLabels[row.pipeline]}</td><td><StatePill state={benchmarkOutcome(row).toLowerCase()} /></td>
              <td>Not exposed by API</td><td className="benchmark-answer-cell">{row.answer ?? "No response recorded"}</td><td>{benchmarkNumber(row.latency_ms, " ms")}</td>
              <td>{row.logical_model_calls === null ? "Calls unknown" : `${row.logical_model_calls} calls`}<small>{row.status === "unsupported" ? "not applicable (unsupported)" : row.provider_total_tokens !== null ? `${row.provider_total_tokens} tokens` : row.status === "completed" && row.logical_model_calls === 0 ? "0 tokens (no model call)" : "tokens unknown"}</small></td>
              <td><StatePill state={row.status} /><small>{row.cost_status}</small></td>
              <td><button className="button-like benchmark-inspect-button" type="button" onClick={() => setInspectedResult(row)}>Details</button></td>
            </tr>)}</tbody>
          </table></div>
        </> : <div className="empty-state"><h3>No benchmark results yet</h3><p>Results populate from persisted benchmark sessions only. Test fixtures are not loaded into the application.</p></div>}
      </Panel>

      <Panel title="Methodology and interpretation" subtitle="Deterministic evaluation; no generated performance claims.">
        <div className="benchmark-methodology-grid">
          <div><strong>Equivalent inputs</strong><p>Fixed pipelines receive the full synthetic source text; adaptive inference receives the matching document collection. Vision is unsupported where the configured pipeline cannot accept it.</p></div>
          <div><strong>Objective grading</strong><p>Numeric normalization, accepted-answer phrases, corpus evidence checks, and exact JSON structure are checked deterministically. Expected answer keys are not exposed by the results API.</p></div>
          <div><strong>Routing and confidence</strong><p>Routing preference is frozen per session. NeuroRoute confidence remains heuristic and is not ground-truth accuracy.</p></div>
          <div><strong>Accounting and coverage</strong><p>Logical calls, HTTP attempts, elapsed time, token usage, and cost are shown only when recorded. Unknown usage/cost and unsupported or failed cases remain explicit.</p></div>
          <div><strong>Matched cohorts</strong><p>Pipeline comparisons use only identical case IDs present in all three pipelines. Small samples and incomplete sessions limit conclusions.</p></div>
          <div><strong>Cancellation and retry</strong><p>Cancellation waits for a bounded pair boundary. HTTP 429 is not retried; resume skips persisted pairs and does not replay uncertain interrupted calls.</p></div>
        </div>
      </Panel>

      {inspectedResult ? (
        <div className="drawer-layer" role="dialog" aria-modal="true" aria-label={`Benchmark result ${inspectedResult.case_id}`}>
          <button className="drawer-scrim" type="button" aria-label="Close result details" onClick={() => setInspectedResult(null)} />
          <aside className="side-drawer benchmark-detail-drawer">
            <header className="side-drawer__header"><div><div className="eyebrow">EVALUATION RECORD</div><h2>{inspectedResult.case_id}</h2></div><button type="button" aria-label="Close result details" onClick={() => setInspectedResult(null)}>×</button></header>
            <div className="side-drawer__content benchmark-detail-content">
              <div className="benchmark-detail-pills"><StatePill state={benchmarkOutcome(inspectedResult).toLowerCase()} /><StatePill state={inspectedResult.status} /></div>
              <p><strong>Pipeline:</strong> {benchmarkPipelineLabels[inspectedResult.pipeline]}</p>
              <p><strong>Category:</strong> {benchmarkCategoryLabels[inspectedResult.category] ?? inspectedResult.category}</p>
              <p><strong>Expected answer:</strong> not exposed by the benchmark API.</p>
              <p><strong>Actual response:</strong></p><pre>{inspectedResult.answer ?? "No response recorded"}</pre>
              <p><strong>Evaluation checks:</strong></p><ul>{Object.entries(inspectedResult.grade.checks).map(([name, passed]) => <li key={name}>{name}: {passed ? "passed" : "failed"}</li>)}</ul>
              {inspectedResult.grade.failure_reason ? <p><strong>Grading:</strong> {inspectedResult.grade.failure_reason}</p> : null}
              <p><strong>Latency:</strong> {benchmarkNumber(inspectedResult.latency_ms, " ms")}</p>
              <p><strong>Logical model calls:</strong> {benchmarkNumber(inspectedResult.logical_model_calls)}</p>
              <p><strong>HTTP attempts:</strong> {benchmarkNumber(inspectedResult.http_attempts)}</p>
              <p><strong>Input / output / thinking / provider total tokens:</strong> {benchmarkNumber(inspectedResult.input_tokens)} / {benchmarkNumber(inspectedResult.output_tokens)} / {benchmarkNumber(inspectedResult.thinking_tokens)} / {benchmarkNumber(inspectedResult.provider_total_tokens)}</p>
              <p><strong>Escalations:</strong> {benchmarkNumber(inspectedResult.escalations)}</p>
              <p><strong>Cost:</strong> {inspectedResult.cost_status} · billed {benchmarkNumber(inspectedResult.actual_billed_cost_usd, " USD")} · estimated {benchmarkNumber(inspectedResult.estimated_equivalent_cost_usd, " USD")}</p>
              {inspectedResult.error_category || inspectedResult.error_message ? <div className="inline-notice inline-notice--warning" role="alert">{inspectedResult.error_category}: {inspectedResult.error_message}</div> : null}
              <p className="benchmark-estimate-note">A separate workflow trace link is not exposed for benchmark records by the current API.</p>
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  );
}

function ArchitecturePage() {
  return (
    <div className="page-stack">
      <PageIntro eyebrow="SYSTEM ARCHITECTURE" title="Architecture" description="The current request-to-answer pipeline and component boundaries." />
      <Panel title="Adaptive inference pipeline" subtitle="Deterministic-first, allowlisted DAG execution">
        <div className="architecture-diagram" aria-label="Adaptive inference pipeline diagram">
          {[
            ["Input", "Prompt, docs, or image"],
            ["Complexity", "Heuristic estimation"],
            ["DAG planner", "Allowlisted topology"],
            ["Async executor", "Parallel components"],
            ["Verification", "Task-aware checks"],
            ["Stopping", "Bounded escalation"],
            ["Telemetry", "SQLite persistence"],
          ].map(([title, detail], index) => (
            <div className="architecture-diagram__node" key={title}>
              {index > 0 ? <span className="architecture-diagram__arrow" aria-hidden="true">→</span> : null}
              <span className="architecture-diagram__number">{String(index + 1).padStart(2, "0")}</span>
              <strong>{title}</strong>
              <small>{detail}</small>
            </div>
          ))}
        </div>
      </Panel>
      <Panel title="Known boundaries" subtitle="Honest deployment limitations">
        <ul className="architecture-list"><li>Lexical TF-IDF retrieval, not semantic embeddings.</li><li>Advanced and verifier may share a provider model slot.</li><li>Confidence is heuristic and explicitly uncalibrated.</li><li>Token limits are best-effort in provider-in-flight execution.</li><li>Prototype runs locally; no public authentication layer is included.</li></ul>
      </Panel>
    </div>
  );
}

export default function App() {
  const [page, setPage] = useState<PageId>("playground");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [backendStatus, setBackendStatus] = useState<BackendConnectionStatus>("checking");
  const [backendHealth, setBackendHealth] = useState<HealthResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);

  const handleHealthUpdate = useCallback((health: HealthResponse | null, healthError: string | null) => {
    if (health) {
      setBackendHealth(health);
      setBackendError(null);
      setBackendStatus(health.database_ready === false ? "degraded" : "connected");
      return;
    }
    setBackendHealth(null);
    setBackendError(healthError);
    setBackendStatus("unreachable");
  }, []);

  useEffect(() => {
    let activeController: AbortController | null = null;
    const probeHealth = () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      void fetchHealth(controller.signal)
        .then((health) => {
          if (controller.signal.aborted) return;
          setBackendHealth(health);
          setBackendError(null);
          setBackendStatus(health.database_ready === false ? "degraded" : "connected");
        })
        .catch((err) => {
          if (isRequestAbortError(err) || controller.signal.aborted) return;
          setBackendHealth(null);
          setBackendError(err instanceof Error ? err.message : "Backend health endpoint unreachable.");
          setBackendStatus("unreachable");
        });
    };

    probeHealth();
    const timer = window.setInterval(probeHealth, 30_000);
    return () => {
      window.clearInterval(timer);
      activeController?.abort();
    };
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem("neuro-route-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("light", theme === "light");
    window.localStorage.setItem("neuro-route-theme", theme);
  }, [theme]);

  const navigate = (next: PageId) => {
    setPage(next);
    setMobileOpen(false);
  };

  const content: Record<PageId, ReactElement> = {
    overview: <OverviewPage onHealthUpdate={handleHealthUpdate} />,
    playground: <InferencePage backendStatus={backendStatus} />,
    workflow: <WorkflowPage />,
    models: <ModelsPage />,
    benchmarks: <BenchmarksPage />,
    history: <HistoryPage />,
    architecture: <ArchitecturePage />,
  };

  const sidebarDotClass = backendStatus === "connected"
    ? "status-indicator"
    : backendStatus === "degraded"
    ? "status-indicator status-indicator--preview"
    : backendStatus === "unreachable"
    ? "status-indicator status-indicator--error"
    : "status-indicator status-indicator--muted";

  const sidebarStatusCopy = backendStatus === "connected" && backendHealth
    ? `Live backend connected · ${backendHealth.configured_slots}/${backendHealth.total_slots} slots`
    : backendStatus === "degraded"
    ? "Backend degraded · DB unavailable"
    : backendStatus === "unreachable"
    ? "Backend unreachable"
    : "Checking backend…";

  return (
    <div className={`app-shell${collapsed ? " app-shell--collapsed" : ""}`}>
      <aside className={`app-sidebar${mobileOpen ? " app-sidebar--open" : ""}`}>
        <div className="sidebar-brand-row"><button className="brand-link" type="button" onClick={() => navigate("playground")}><span className="brand-lockup"><svg className="brand-mark" viewBox="0 0 40 40" aria-label="NeuroRoute mark"><path d="M8 11h10l5 8h9M8 29h10l5-8h9" /><circle cx="8" cy="11" r="3" /><circle cx="8" cy="29" r="3" /><circle cx="32" cy="19" r="3" /></svg><span className="brand-lockup__text"><strong className="brand-name">Neuro<span>Route</span></strong><small className="brand-caption">AI INFERENCE LAYER</small></span></span></button>
          <button className="sidebar-collapse-button" type="button" title={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed((value) => !value)}>{collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}</button>
          <button className="sidebar-mobile-close" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X /></button>
        </div>
        <div className="workspace-switcher"><span className="workspace-switcher__glyph">S</span>{collapsed ? null : <span className="workspace-switcher__copy"><strong>SpectoV · 2026</strong><small>Artificial Intelligence</small></span>}</div>
        <nav className="sidebar-nav" aria-label="Main navigation">
          {(["COMMAND", "ROUTING", "OBSERVABILITY"] as const).map((group) => (
            <div className="sidebar-nav__group" key={group}>
              {collapsed ? <div className="sidebar-nav__rule" /> : <div className="sidebar-nav__label">{group}</div>}
              {nav.filter((item) => item.group === group).map((item) => {
                const Icon = item.icon;
                return <button key={item.id} type="button" aria-label={item.label} className={`sidebar-link${page === item.id ? " is-active" : ""}`} onClick={() => navigate(item.id)} title={collapsed ? item.label : undefined}><Icon aria-hidden="true" />{collapsed ? null : <span>{item.label}</span>}{page === item.id && !collapsed ? <span className="sidebar-link__indicator" /> : null}</button>;
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer" title={backendError ?? undefined}><div className="sidebar-status"><span className={sidebarDotClass} />{collapsed ? null : <span><strong>{backendHealth?.service ?? "Local prototype"}</strong><small>{sidebarStatusCopy}</small></span>}</div></div>
      </aside>
      {mobileOpen ? <button className="mobile-sidebar-scrim" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)} /> : null}
      <div className="app-main">
        <header className="topbar">
          <div className="topbar__left"><button className="mobile-menu-button" type="button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu /></button><div className="topbar-workspace"><span className="topbar-workspace__root">NeuroRoute AI</span><span className="topbar-workspace__slash">/</span><span>{nav.find((item) => item.id === page)?.label}</span></div></div>
          <div className="topbar__right"><button className="topbar-theme-button" type="button" aria-label="Toggle theme" onClick={() => setTheme((value) => value === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun /> : <Moon />}</button></div>
        </header>
        <main className="app-content">{content[page]}</main>
      </div>
    </div>
  );
}
