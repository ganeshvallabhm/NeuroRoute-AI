import { lazy, Suspense, useEffect, useRef, useState, type ReactElement } from "react";
import {
  Activity,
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

function InferencePage() {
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
    void fetchDocuments(controller.signal).then((value) => setDocs(value.documents)).catch((err) => {
      if (!isRequestAbortError(err)) setError("Document list unavailable.");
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

  return (
    <div className="page-stack playground-page">
      <PageIntro eyebrow="INFERENCE WORKSPACE · SNH-AI-02" title="Inference Playground" description="Submit real requests through the NeuroRoute adaptive DAG." action={<span className="preview-flag"><span className="preview-flag__dot" />LIVE BACKEND</span>} />
      <Panel className="composer-panel">
        <div className="composer-topline">
          <div><span className="eyebrow">REQUEST COMPOSER</span><small>Real inference · bounded execution</small></div>
          <button className="budget-button" type="button" onClick={() => setBudgetOpen(true)}><Settings2 aria-hidden="true" />Budget</button>
        </div>
        <label className="composer-label" htmlFor="neuro-query">Request</label>
        <textarea id="neuro-query" aria-label="Inference query" className="query-input" value={query} onChange={(event) => setQuery(event.target.value)} rows={3} placeholder="Enter a query, document question, calculation, or vision task…" />
        <div className="composer-controls">
          <div className="composer-attachments">
            <label className="button-like upload-button"><input type="file" accept=".txt,.pdf" onChange={(event) => void uploadDocument(event.target.files?.[0])} /><FileText aria-hidden="true" />Add PDF/TXT</label>
            <label className="button-like upload-button"><input type="file" accept="image/png,image/jpeg" onChange={(event) => attachImage(event.target.files?.[0])} /><Image aria-hidden="true" />Add image</label>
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
        {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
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
      setRuns(response.runs);
      const inferenceRun = response.runs.find((run) => run.endpoint === "/api/v1/infer");
      if (inferenceRun) setSelectedRun(inferenceRun.run_id);
    }).catch((err) => {
      if (isRequestAbortError(err)) return;
      setError(err instanceof Error ? err.message : "Unable to load execution history.");
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedRun) return;
    const controller = new AbortController();
    setError(null);
    void fetchRunWorkflow(selectedRun, controller.signal).then((value) => setWorkflow({ workflow_graph: value.workflow_graph, graph_revisions: value.graph_revisions })).catch((err) => {
      if (isRequestAbortError(err)) return;
      setError(err instanceof Error ? err.message : "Unable to load workflow.");
    });
    return () => controller.abort();
  }, [selectedRun]);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="EXECUTION GRAPH · LIVE" title="Workflow Explorer" description="Inspect the real DAG and revision history from persisted inference runs." />
      {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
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

function OverviewPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<TelemetrySummaryResponse | null>(null);
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      fetchHealth(controller.signal),
      fetchTelemetrySummary(controller.signal),
      fetchModelsStatus(controller.signal),
      fetchRoutingPolicy(controller.signal),
      fetchTelemetryRuns(8, controller.signal),
    ])
      .then((results) => {
        if (results[0].status === "fulfilled") setHealth(results[0].value);
        if (results[1].status === "fulfilled") setSummary(results[1].value);
        if (results[2].status === "fulfilled") setModels(results[2].value);
        if (results[3].status === "fulfilled") setPolicy(results[3].value);
        if (results[4].status === "fulfilled") setRuns(results[4].value.runs);
        const realFailures = results.filter((result) => result.status === "rejected")
          .map((result) => result.status === "rejected" ? result.reason : null)
          .filter((reason) => !isRequestAbortError(reason));
        if (realFailures.length > 0) setError("Some backend telemetry sources are unavailable.");
      })
      .catch((err) => {
        if (isRequestAbortError(err)) return;
        setError(err instanceof Error ? err.message : "Overview unavailable.");
      });
    return () => controller.abort();
  }, []);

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

  return (
    <div className="page-stack">
      <PageIntro eyebrow="SYSTEM OVERVIEW · LOCAL" title="NeuroRoute Command" description="Measured backend health, execution volume, and cost coverage." />
      {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
      <div className="overview-metrics-grid">
        <MetricTile label="Backend" value={health?.status.toUpperCase() ?? "Checking"} detail={health ? `${health.configured_slots}/${health.total_slots} slots configured` : "No live health response"} tone="green" />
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
          {runs.length > 0 ? <div className="activity-list">{runs.map((run) => <div className="activity-row" key={run.run_id}><div><code>{run.run_id.slice(0, 12)}</code><span>{run.request_summary || "No request summary"}</span></div><StatePill state={run.status} /><strong>{run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}</strong></div>)}</div> : <div className="empty-state"><h3>No execution activity</h3><p>Execute a request to begin telemetry.</p></div>}
        </Panel>
        <div className="overview-side-column">
          <Panel title="Configured models" subtitle="Live slot registry">
            {models?.slots?.length ? models.slots.map((slot) => <div className="health-row" key={slot.slot}><span>{slot.slot}</span><strong>{slot.configured ? "Configured" : "Unconfigured"}</strong></div>) : <div className="empty-state"><h3>Model status unavailable</h3><p>No model slot data was returned.</p></div>}
          </Panel>
          <Panel title="Routing policy" subtitle="Historical labeled evidence">
            {policy?.stats.length ? policy.stats.map((stat) => <div className="health-row" key={`${stat.capability_key}-${stat.component_id}`}><span>{stat.component_id}</span><strong>{stat.sample_count} samples</strong></div>) : <div className="empty-state"><h3>No routing evidence</h3><p>The 5-sample threshold has not been reached.</p></div>}
          </Panel>
        </div>
      </div>
      <Panel title="Component utilization" subtitle="Measured component execution counts">
        {componentStats.length ? <div className="component-utilization">{componentStats.map((component) => <div className="utilization-row" key={component.component_id}><span><code>{component.component_id}</code><small>{component.component_category}</small></span><strong>{component.execution_count}</strong><em>{Number.isFinite(component.avg_latency_ms) ? `${component.avg_latency_ms.toFixed(1)} ms avg` : "Latency unavailable"}</em></div>)}</div> : <div className="empty-state"><h3>No component telemetry</h3><p>Component utilization will appear after execution.</p></div>}
      </Panel>
    </div>
  );
}

function ModelsPage() {
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [components, setComponents] = useState<ComponentsResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const probeController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchModelsStatus(controller.signal), fetchComponents(controller.signal), fetchRoutingPolicy(controller.signal)])
      .then(([modelStatus, componentStatus, routingPolicy]) => {
        setModels(modelStatus);
        setComponents(componentStatus);
        setPolicy(routingPolicy);
      })
      .catch((err) => {
        if (isRequestAbortError(err)) return;
        setMessage(err instanceof Error ? err.message : "Model registry unavailable.");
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
      {message ? <div className="inline-notice" role="status">{message}</div> : null}
      <div className="model-slot-grid">
        {models?.slots.map((slot) => (
          <Panel key={slot.slot} className="model-slot-card">
            <div className="model-slot-card__top"><div className="model-slot-icon"><Boxes aria-hidden="true" /></div><span className="model-slot-label">{slot.slot} slot</span></div>
            <div className="model-slot-card__id"><code>{slot.model_id}</code><span>{slot.provider}</span></div>
            <div className="model-slot-card__status"><span><i className="status-indicator" />{slot.configured ? "configured" : "unconfigured"}</span></div>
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
    void fetchTelemetryRuns(50, controller.signal).then((response) => setRuns(response.runs)).catch((err) => {
      if (isRequestAbortError(err)) return;
      setError(err instanceof Error ? err.message : "Unable to load history.");
    });
    return () => controller.abort();
  }, []);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="PERSISTED OBSERVABILITY" title="Execution History" description="Recent inference, tool, upload, and provider events from SQLite." />
      {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
      <Panel title="Recent runs" subtitle={`${runs.length} persisted runs loaded`}>
        {runs.length ? (
          <div className="table-scroll"><table className="data-table"><thead><tr><th>Run</th><th>Endpoint</th><th>Status</th><th>Latency</th><th>Tokens</th><th>Cost</th></tr></thead><tbody>
            {runs.map((run) => <tr key={run.run_id}><td><code>{run.run_id.slice(0, 12)}</code></td><td>{run.endpoint}</td><td><StatePill state={run.status} /></td><td>{run.total_latency_ms === null ? "Unknown" : `${Math.round(run.total_latency_ms)} ms`}</td><td>{run.total_tokens === null ? "Unknown" : run.total_tokens}</td><td>{run.cost_status}</td></tr>)}
          </tbody></table></div>
        ) : <div className="empty-state"><h3>No execution history</h3><p>Persisted runs will appear after backend operations.</p></div>}
      </Panel>
    </div>
  );
}

function BenchmarksPage() {
  return (
    <div className="page-stack">
      <PageIntro eyebrow="PERFORMANCE EVALUATION" title="Benchmark Lab" description="Actual benchmark data will appear here; no improvements are claimed yet." />
      <div className="benchmark-pipelines">
        <MetricTile label="Fixed lightweight" value="Not run" detail="no benchmark dataset" tone="neutral" />
        <MetricTile label="Fixed advanced" value="Not run" detail="no benchmark dataset" tone="neutral" />
        <MetricTile label="NeuroRoute adaptive" value="Not run" detail="no benchmark dataset" tone="violet" />
      </div>
      <Panel title="Benchmark comparison" subtitle="Waiting for a real benchmark execution"><div className="empty-state"><h3>No measurements available</h3><p>Accuracy, latency, cost, and token comparisons will remain empty until the benchmark suite is executed.</p></div></Panel>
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
    overview: <OverviewPage />,
    playground: <InferencePage />,
    workflow: <WorkflowPage />,
    models: <ModelsPage />,
    benchmarks: <BenchmarksPage />,
    history: <HistoryPage />,
    architecture: <ArchitecturePage />,
  };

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
                return <button key={item.id} type="button" className={`sidebar-link${page === item.id ? " is-active" : ""}`} onClick={() => navigate(item.id)} title={collapsed ? item.label : undefined}><Icon aria-hidden="true" />{collapsed ? null : <span>{item.label}</span>}{page === item.id && !collapsed ? <span className="sidebar-link__indicator" /> : null}</button>;
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer"><div className="sidebar-status"><span className="status-indicator" />{collapsed ? null : <span><strong>Local prototype</strong><small>Live backend connected</small></span>}</div></div>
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
