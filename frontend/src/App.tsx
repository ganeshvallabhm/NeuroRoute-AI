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

const nav: Array<{ id: PageId; label: string; icon: typeof Gauge }> = [
  { id: "overview", label: "Overview", icon: Gauge },
  { id: "playground", label: "Inference Playground", icon: BrainCircuit },
  { id: "workflow", label: "Workflow Explorer", icon: Workflow },
  { id: "models", label: "Model Registry", icon: Boxes },
  { id: "benchmarks", label: "Benchmark Lab", icon: Activity },
  { id: "history", label: "Execution History", icon: FileClock },
  { id: "architecture", label: "Architecture", icon: Network },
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
  const requestController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchDocuments(controller.signal).then((value) => setDocs(value.documents)).catch(() => {});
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
      });
      setResult(response);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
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
        <div className="composer-topline"><div><span className="eyebrow">REQUEST COMPOSER</span><small>Real inference · bounded execution</small></div></div>
        <textarea aria-label="Inference query" className="query-input" value={query} onChange={(event) => setQuery(event.target.value)} rows={3} placeholder="Enter a query, document question, calculation, or vision task…" />
        <div className="composer-controls">
          <div className="composer-attachments">
            <label className="button-like"><input type="file" accept=".txt,.pdf" onChange={(event) => void uploadDocument(event.target.files?.[0])} />Add PDF/TXT</label>
            <label className="button-like"><input type="file" accept="image/png,image/jpeg" onChange={(event) => attachImage(event.target.files?.[0])} />Add image</label>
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
            <button className="run-button" type="button" disabled={running || !query.trim()} onClick={() => void execute()}><BrainCircuit aria-hidden="true" />{running ? "Executing…" : "Run inference"}</button>
          </div>
        </div>
        <div className="budget-grid">
          <label>Model calls<input type="number" min={0} max={20} value={maxModelCalls} onChange={(event) => setMaxModelCalls(Number(event.target.value))} /></label>
          <label>Duration (s)<input type="number" min={1} max={120} value={maxExecutionSeconds} onChange={(event) => setMaxExecutionSeconds(Number(event.target.value))} /></label>
          <label>Token budget<input type="number" min={64} max={100000} value={maxTokenBudget} onChange={(event) => setMaxTokenBudget(Number(event.target.value))} /></label>
          <label>Escalations<input type="number" min={0} max={5} value={maxEscalations} onChange={(event) => setMaxEscalations(Number(event.target.value))} /></label>
        </div>
        {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
      </Panel>

      {result ? (
        <div className="playground-result-grid">
          <Panel title="Response" subtitle={result.execution_status} action={<StatePill state={result.answer_assurance} />} className="response-panel">
            <div className="response-copy">{result.final_answer ?? "No final answer was produced."}</div>
            {result.partial_results && Object.keys(result.partial_results).length > 0 ? <div className="evidence-block"><div className="evidence-block__title"><strong>Partial results</strong></div><pre>{JSON.stringify(result.partial_results, null, 2)}</pre></div> : null}
            {result.evidence_citations.map((citation) => <div className="evidence-item" key={citation.chunk_id}><strong>{citation.source_filename}</strong><p>{citation.excerpt}</p></div>)}
            <div className="response-actions"><button type="button" onClick={() => void submitFeedback(true)}>Correct</button><button type="button" onClick={() => void submitFeedback(false)}>Incorrect</button>{feedback ? <span>{feedback}</span> : null}</div>
          </Panel>
          <Panel title="Execution" subtitle="Measured backend telemetry">
            <div className="metric-grid">
              <MetricTile label="Model calls" value={String(result.model_calls)} detail={`of ${maxModelCalls}`} tone="violet" />
              <MetricTile label="Latency" value={`${Math.round(result.total_latency_ms)} ms`} detail="client response" tone="cyan" />
              <MetricTile label="Tokens" value={result.total_tokens === null ? "Unknown" : String(result.total_tokens)} detail="provider reported" tone="green" />
              <MetricTile label="Cost" value={costCoverage?.complete ? (costCoverage.value === null ? "Unknown" : `$${costCoverage.value}`) : "Partially known"} detail={`${costCoverage?.unknown_model_calls ?? 0} unknown calls`} tone="amber" />
            </div>
            <div className="routing-explanation"><div className="eyebrow">TERMINATION</div><p>{result.termination_reason}</p><code>{result.termination_reason_code}</code></div>
          </Panel>
        </div>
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
    }).catch((err) => setError(err instanceof Error ? err.message : "Unable to load execution history."));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selectedRun) return;
    const controller = new AbortController();
    setError(null);
    void fetchRunWorkflow(selectedRun, controller.signal).then((value) => setWorkflow({ workflow_graph: value.workflow_graph, graph_revisions: value.graph_revisions })).catch((err) => setError(err instanceof Error ? err.message : "Unable to load workflow."));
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
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchHealth(controller.signal), fetchTelemetrySummary(controller.signal)])
      .then(([healthResponse, summaryResponse]) => {
        setHealth(healthResponse);
        setSummary(summaryResponse);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Overview unavailable."));
    return () => controller.abort();
  }, []);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="SYSTEM OVERVIEW · LOCAL" title="NeuroRoute Command" description="Measured backend health, execution volume, and cost coverage." />
      {error ? <div className="inline-notice tone-warning" role="alert">{error}</div> : null}
      <div className="metric-grid">
        <MetricTile label="Backend" value={health?.status.toUpperCase() ?? "Checking"} detail={health ? `${health.configured_slots}/${health.total_slots} slots configured` : "No live health response"} tone="green" />
        <MetricTile label="Runs" value={String(summary?.total_runs ?? 0)} detail="persisted executions" tone="violet" />
        <MetricTile label="Component calls" value={String(summary?.total_component_executions ?? 0)} detail="including tools and models" tone="cyan" />
        <MetricTile label="Cost coverage" value={summary?.cost_coverage.complete ? "Complete" : "Partial"} detail={`${summary?.unknown_cost_execution_count ?? 0} unknown model costs`} tone="amber" />
      </div>
      <Panel title="Run status mix" subtitle="Actual persisted status counts">
        {summary ? Object.entries(summary.runs_by_status).map(([status, count]) => <div className="route-summary-list" key={status}><div><span>{status}</span><strong>{count}</strong></div></div>) : <div className="empty-state"><h3>No telemetry</h3><p>Execute a request to begin telemetry.</p></div>}
      </Panel>
    </div>
  );
}

function ModelsPage() {
  const [models, setModels] = useState<ModelsStatusResponse | null>(null);
  const [components, setComponents] = useState<ComponentsResponse | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyResponse | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([fetchModelsStatus(controller.signal), fetchComponents(controller.signal), fetchRoutingPolicy(controller.signal)])
      .then(([modelStatus, componentStatus, routingPolicy]) => {
        setModels(modelStatus);
        setComponents(componentStatus);
        setPolicy(routingPolicy);
      })
      .catch((err) => setMessage(err instanceof Error ? err.message : "Model registry unavailable."));
    return () => controller.abort();
  }, []);

  const probe = async (slot?: "lightweight" | "advanced" | "vision" | "verifier") => {
    setMessage("Testing provider connectivity…");
    try {
      const response = await testModelConnectivity(slot);
      setMessage(`${response.results.length} slot probe(s) completed; ${response.connected_count} reachable.`);
    } catch (err) {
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
    void fetchTelemetryRuns(50, controller.signal).then((response) => setRuns(response.runs)).catch((err) => setError(err instanceof Error ? err.message : "Unable to load history."));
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
      <div className="metric-grid">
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
        <div className="architecture-flow">
          {["Input", "Complexity", "DAG planner", "Async executor", "Verification", "Stopping policy", "Persisted telemetry"].map((step, index) => <div className="architecture-step" key={step}><strong>{index + 1}</strong><span>{step}</span></div>)}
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
        <div className="sidebar-brand-row"><button className="brand-link" type="button" onClick={() => navigate("playground")}><span className="brand-lockup"><span className="brand-mark">NR</span><span className="brand-lockup__text"><strong className="brand-name">Neuro<span>Route</span></strong><small className="brand-caption">AI INFERENCE LAYER</small></span></span></button>
          <button className="sidebar-collapse-button" type="button" title={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed((value) => !value)}>{collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}</button>
          <button className="sidebar-mobile-close" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X /></button>
        </div>
        <div className="workspace-switcher"><span className="workspace-switcher__glyph">S</span>{collapsed ? null : <span className="workspace-switcher__copy"><strong>SpectoV · 2026</strong><small>Artificial Intelligence</small></span>}</div>
        <nav className="sidebar-nav" aria-label="Main navigation">
          {nav.map((item) => {
            const Icon = item.icon;
            return <button key={item.id} type="button" className={`sidebar-link${page === item.id ? " is-active" : ""}`} onClick={() => navigate(item.id)} title={collapsed ? item.label : undefined}><Icon aria-hidden="true" />{collapsed ? null : <span>{item.label}</span>}</button>;
          })}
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
