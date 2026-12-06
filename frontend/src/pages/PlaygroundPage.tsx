import {
  lazy,
  Suspense,
  useEffect,
  useRef,
  useState,
  type ReactElement,
} from "react";
import {
  Calculator,
  FileText,
  HelpCircle,
  Image as ImageIcon,
  Play,
  Settings2,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Workflow as WorkflowIcon,
  X,
} from "lucide-react";
import {
  fetchDocuments,
  isRequestAbortError,
  isRequestTimeoutError,
  runAdaptiveInference,
  submitRunFeedback,
  uploadDocumentFile,
  type DocumentSummaryDTO,
  type InferResponseDTO,
  type OptimizationPreference,
} from "../lib/api";
import { InlineNotice, MetricTile, PageIntro, Panel, StatePill } from "../components/ui";

const WorkflowCanvas = lazy(() =>
  import("../components/WorkflowCanvas").then((module) => ({ default: module.WorkflowCanvas })),
);

export type BackendConnectionStatus = "checking" | "connected" | "degraded" | "unreachable";

interface ExamplePreset {
  label: string;
  query: string;
  badge: string;
  offlineSafe: boolean;
  setCalls?: number;
}

const examplePresets: ExamplePreset[] = [
  {
    label: "Safe Arithmetic (247 * 36)",
    query: "Calculate 247 * 36",
    badge: "0 model calls",
    offlineSafe: true,
    setCalls: 4,
  },
  {
    label: "Safe Arithmetic (19 * 43)",
    query: "Calculate 19 * 43",
    badge: "0 model calls",
    offlineSafe: true,
    setCalls: 4,
  },
  {
    label: "Simple factual",
    query: "What is the capital of France?",
    badge: "Uses LLM",
    offlineSafe: false,
    setCalls: 4,
  },
  {
    label: "Document grounded",
    query: "According to the uploaded document, summarize the key policy.",
    badge: "Uses doc + LLM",
    offlineSafe: false,
    setCalls: 4,
  },
  {
    label: "Compound doc + math",
    query: "Based on the uploaded document, calculate 247 * 36 and summarize the key policy.",
    badge: "Parallel DAG + LLM",
    offlineSafe: false,
    setCalls: 4,
  },
  {
    label: "Image analysis",
    query: "Describe the main color and object visible in this image.",
    badge: "Uses Vision LLM",
    offlineSafe: false,
    setCalls: 4,
  },
  {
    label: "Budget exhaustion",
    query: "What is the capital of France?",
    badge: "Sets max calls = 0",
    offlineSafe: true,
    setCalls: 0,
  },
];

export function PlaygroundPage({
  backendStatus,
  draftQuery,
  draftNonce,
  onOpenWorkflow,
  onOpenGuide,
}: {
  backendStatus: BackendConnectionStatus;
  draftQuery?: string;
  draftNonce?: number;
  onOpenWorkflow?: (runId: string) => void;
  onOpenGuide?: () => void;
}): ReactElement {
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
    if (draftNonce && draftQuery) {
      setQuery(draftQuery);
      setMaxModelCalls(4);
    }
  }, [draftNonce, draftQuery]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchDocuments(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setDocs(value.documents);
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError("Document list unavailable.");
        }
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
      const response = await runAdaptiveInference(
        {
          query: query.trim(),
          optimization_preference: preference,
          document_ids: selectedDocs,
          image_base64: imageBase64,
          image_content_type: imageMime,
          max_model_calls: maxModelCalls,
          max_execution_seconds: maxExecutionSeconds,
          max_token_budget: maxTokenBudget,
          max_escalations: maxEscalations,
        },
        requestController.current.signal,
      );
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
  const statusBadgeLabel =
    backendStatus === "connected"
      ? "LIVE BACKEND"
      : backendStatus === "degraded"
      ? "BACKEND DEGRADED"
      : backendStatus === "unreachable"
      ? "BACKEND OFFLINE"
      : "CHECKING BACKEND";

  const isZeroModelExecution =
    result !== null && result.model_calls === 0 && result.execution_status === "completed";

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="INFERENCE PLAYGROUND · ADAPTIVE DAG EXECUTION"
        title="Inference Playground"
        description="Test deterministic tool offload, bounded execution budgets, document grounding, and workflow verification."
        action={(
          <>
            {onOpenGuide ? (
              <button type="button" className="btn-secondary btn-sm" onClick={onOpenGuide}>
                <HelpCircle aria-hidden="true" />
                Quick start guide
              </button>
            ) : null}
            <span className={`badge-tag ${backendStatus === "connected" ? "badge-tag--teal" : "badge-tag--amber"}`}>
              {statusBadgeLabel}
            </span>
          </>
        )}
      />

      <InlineNotice tone="info">
        <strong>Safe offline math vs provider quota:</strong> Symbolic arithmetic (for example{" "}
        <code>Calculate 247 * 36</code> or <code>Calculate 19 * 43</code>) runs locally inside the AST{" "}
        <code>tool.calculator</code> component with zero external LLM calls. Factual, document, compound, and image requests may
        call external Gemini models and consume provider quota.
      </InlineNotice>

      <Panel
        title="Request composer"
        subtitle="Enter a prompt, optional PDF/TXT documents or PNG/JPEG image, and budget constraints"
        action={(
          <button className="btn-secondary btn-sm" type="button" aria-label="Budget" onClick={() => setBudgetOpen(true)}>
            <Settings2 aria-hidden="true" />
            Budget ({maxModelCalls} calls)
          </button>
        )}
      >
        <label className="form-field">
          <span className="form-field__label">Inference query</span>
          <textarea
            id="neuro-query"
            aria-label="Inference query"
            className="textarea-control"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            rows={3}
            placeholder="Try safe local math like 'Calculate 247 * 36', or enter a document, reasoning, or vision query…"
          />
        </label>

        <div className="composer-controls">
          <div className="attachment-strip">
            <label className="btn-secondary btn-sm upload-label">
              <input
                type="file"
                accept=".txt,.pdf"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  void uploadDocument(file);
                }}
              />
              <FileText aria-hidden="true" />
              Add PDF/TXT
            </label>

            <label className="btn-secondary btn-sm upload-label">
              <input
                type="file"
                accept="image/png,image/jpeg"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  event.target.value = "";
                  attachImage(file);
                }}
              />
              <ImageIcon aria-hidden="true" />
              Add image
            </label>

            {docs.map((doc) => (
              <label className="file-chip" key={doc.document_id}>
                <input
                  type="checkbox"
                  checked={selectedDocs.includes(doc.document_id)}
                  onChange={() =>
                    setSelectedDocs((current) =>
                      current.includes(doc.document_id)
                        ? current.filter((id) => id !== doc.document_id)
                        : [...current, doc.document_id],
                    )
                  }
                />
                <span>{doc.filename}</span>
              </label>
            ))}

            {imageName ? (
              <span className="file-chip">
                <span>{imageName}</span>
                <button type="button" aria-label="Remove image" onClick={() => attachImage(undefined)}>
                  <X aria-hidden="true" />
                </button>
              </span>
            ) : null}
          </div>

          <div className="submit-strip">
            <label htmlFor="optimization-mode" className="form-field__label">
              Mode
            </label>
            <select
              id="optimization-mode"
              className="select-control select-control--compact"
              value={preference}
              onChange={(event) => setPreference(event.target.value as OptimizationPreference)}
            >
              <option value="balanced">Balanced</option>
              <option value="speed">Speed</option>
              <option value="cost_efficiency">Cost efficiency</option>
              <option value="reliability">Reliability</option>
            </select>

            <button
              className="btn-primary"
              type="button"
              disabled={running || !query.trim()}
              onClick={() => void execute()}
            >
              {running ? <span className="button-spinner" /> : <Play aria-hidden="true" />}
              {running ? "Executing…" : "Run inference"}
            </button>
          </div>
        </div>

        <div className="scenario-strip">
          <span style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "13px", fontWeight: 600, color: "var(--text-secondary)" }}>
            <Sparkles aria-hidden="true" style={{ width: 15, height: 15, color: "var(--accent-primary)" }} />
            Examples:
          </span>
          {examplePresets.map((preset) => (
            <button
              type="button"
              key={preset.label}
              className={`chip-button${preset.offlineSafe ? " chip-button--safe" : ""}`}
              title={`${preset.badge} — ${preset.offlineSafe ? "Safe local test" : "May call external model API"}`}
              onClick={() => {
                setQuery(preset.query);
                if (preset.setCalls !== undefined) setMaxModelCalls(preset.setCalls);
                else if (maxModelCalls === 0) setMaxModelCalls(4);
              }}
            >
              <span>{preset.label}</span>
              <small style={{ color: preset.offlineSafe ? "var(--accent-primary)" : "var(--text-muted)", fontWeight: 500 }}>
                ({preset.badge})
              </small>
            </button>
          ))}
        </div>

        {error ? (
          <div style={{ marginTop: "14px" }}>
            <InlineNotice tone="danger" role="alert">{error}</InlineNotice>
          </div>
        ) : null}
      </Panel>

      {budgetOpen ? (
        <div className="drawer-layer" role="dialog" aria-modal="true" aria-label="Execution budget">
          <button
            className="drawer-scrim"
            type="button"
            aria-label="Close execution budget"
            onClick={() => setBudgetOpen(false)}
          />
          <aside className="side-drawer">
            <header className="side-drawer__header">
              <div>
                <div className="eyebrow">EXECUTION BUDGET</div>
                <h2>Computational limits</h2>
              </div>
              <button type="button" className="btn-icon" aria-label="Close budget" onClick={() => setBudgetOpen(false)}>
                <X aria-hidden="true" />
              </button>
            </header>
            <div className="side-drawer__content">
              <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
                Limits apply atomically across model reservations, async deadlines, and bounded escalations.
                Set Maximum model calls to <code>0</code> to test clean budget exhaustion offline.
              </p>
              <label className="form-field">
                <span className="form-field__label">Maximum model calls</span>
                <input
                  className="text-input"
                  type="number"
                  min={0}
                  max={20}
                  value={maxModelCalls}
                  onChange={(event) => setMaxModelCalls(Math.min(20, Math.max(0, Number(event.target.value))))}
                />
              </label>
              <label className="form-field">
                <span className="form-field__label">Maximum duration</span>
                <input
                  className="text-input"
                  type="number"
                  min={1}
                  max={120}
                  value={maxExecutionSeconds}
                  onChange={(event) => setMaxExecutionSeconds(Math.min(120, Math.max(1, Number(event.target.value))))}
                />
                <small style={{ color: "var(--text-muted)", fontSize: "12px" }}>Seconds (1 to 120)</small>
              </label>
              <label className="form-field">
                <span className="form-field__label">Maximum token budget</span>
                <input
                  className="text-input"
                  type="number"
                  min={64}
                  max={100000}
                  value={maxTokenBudget}
                  onChange={(event) => setMaxTokenBudget(Math.min(100000, Math.max(64, Number(event.target.value))))}
                />
              </label>
              <label className="form-field">
                <span className="form-field__label">Maximum escalations</span>
                <input
                  className="text-input"
                  type="number"
                  min={0}
                  max={5}
                  value={maxEscalations}
                  onChange={(event) => setMaxEscalations(Math.min(5, Math.max(0, Number(event.target.value))))}
                />
              </label>
              <button className="btn-primary" type="button" onClick={() => setBudgetOpen(false)} style={{ marginTop: "auto" }}>
                Apply limits
              </button>
            </div>
          </aside>
        </div>
      ) : null}

      {result ? (
        <>
          <div className="two-col-grid">
            <Panel
              title="Execution workflow (DAG)"
              subtitle={`${result.workflow_graph.nodes.length} node(s) · revision ${result.workflow_graph.revision}`}
              action={(
                <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                  {isZeroModelExecution ? (
                    <span className="badge-tag badge-tag--teal">No external model required</span>
                  ) : null}
                  {onOpenWorkflow ? (
                    <button type="button" className="btn-secondary btn-sm" onClick={() => onOpenWorkflow(result.run_id)}>
                      <WorkflowIcon aria-hidden="true" />
                      Inspect DAG
                    </button>
                  ) : null}
                </div>
              )}
            >
              <Suspense fallback={<div className="empty-state"><p>Loading workflow visualization…</p></div>}>
                <WorkflowCanvas graph={result.workflow_graph} compact={false} />
              </Suspense>
              {isZeroModelExecution ? (
                <div style={{ marginTop: "12px" }}>
                  <InlineNotice tone="success">
                    <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                      <Calculator aria-hidden="true" style={{ width: 16, height: 16 }} />
                      <span>
                        <strong>Why no AI model ran:</strong> Symbolic arithmetic is evaluated locally using Python&apos;s AST
                        math parser (zero <code>eval()</code>, exact output, zero model calls).
                      </span>
                    </div>
                  </InlineNotice>
                </div>
              ) : null}
              <p style={{ margin: "12px 0 0", fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
                <strong>Planner route:</strong> {result.workflow_graph.rationale || "Planned adaptive topology."}
              </p>
            </Panel>

            <Panel
              title="Response & verification"
              subtitle={`Run ID: ${result.run_id.slice(0, 12)} · Status: ${result.execution_status}`}
              action={<StatePill state={result.answer_assurance} />}
            >
              <div className="stack-md">
                <div className="response-copy">{result.final_answer ?? "No final answer was produced."}</div>

                <div
                  style={{
                    padding: "12px 14px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-elevated)",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "8px", marginBottom: "6px" }}>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontWeight: 600, fontSize: "14px" }}>
                      <ShieldCheck aria-hidden="true" style={{ width: 16, height: 16, color: "var(--accent-primary)" }} />
                      Confidence & assurance
                    </span>
                    <span className="mono" style={{ fontSize: "13px" }}>
                      {result.confidence.score === null ? "Unverified (null)" : `${result.confidence.score} (${result.confidence.level})`}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: "13px", color: "var(--text-secondary)", lineHeight: 1.5 }}>
                    Explicitly uncalibrated heuristic estimate (<code>is_heuristic={String(result.confidence.is_heuristic)}</code>), not statistical accuracy.
                    Task types: <code>{result.request_analysis.detected_task_types.join(", ") || "none"}</code> · Band:{" "}
                    <code>{result.request_analysis.complexity_band}</code> ({result.request_analysis.complexity_score}).
                  </p>
                </div>

                {result.verification_results.length > 0 ? (
                  <div className="stack-sm">
                    <div className="eyebrow">VERIFICATION CHECKS</div>
                    {result.verification_results.map((check) => (
                      <div
                        key={check.check_name}
                        style={{
                          padding: "10px 12px",
                          borderRadius: "6px",
                          border: "1px solid var(--border-subtle)",
                          background: "var(--bg-elevated)",
                          fontSize: "13px",
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: "8px", marginBottom: "4px" }}>
                          <code>{check.check_name}</code>
                          <StatePill state={check.passed === true ? "verified" : check.passed === false ? "failed" : "unknown"} />
                        </div>
                        <span style={{ color: "var(--text-secondary)" }}>{check.details}</span>
                      </div>
                    ))}
                  </div>
                ) : null}

                {result.evidence_citations.length > 0 ? (
                  <div className="stack-sm">
                    <div className="eyebrow">DOCUMENT EVIDENCE</div>
                    {result.evidence_citations.map((citation) => (
                      <div className="evidence-item" key={citation.chunk_id}>
                        <strong>
                          {citation.source_filename}
                          {citation.page_number !== null ? ` · page ${citation.page_number}` : ""}
                        </strong>
                        <p>{citation.excerpt}</p>
                      </div>
                    ))}
                  </div>
                ) : null}

                {result.partial_results && Object.keys(result.partial_results).length > 0 ? (
                  <details style={{ fontSize: "13px", color: "var(--text-secondary)" }}>
                    <summary style={{ cursor: "pointer", fontWeight: 600, color: "var(--text-primary)" }}>
                      Partial tool outputs
                    </summary>
                    <pre
                      style={{
                        marginTop: "8px",
                        padding: "10px",
                        borderRadius: "6px",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-canvas)",
                        overflow: "auto",
                        fontSize: "12px",
                      }}
                    >
                      {JSON.stringify(result.partial_results, null, 2)}
                    </pre>
                  </details>
                ) : null}

                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "10px",
                    paddingTop: "12px",
                    borderTop: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ fontSize: "13px", color: "var(--text-secondary)" }}>
                    Label this run for the routing optimizer:
                  </span>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => void submitFeedback(true)}>
                      <ThumbsUp aria-hidden="true" />
                      Correct
                    </button>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => void submitFeedback(false)}>
                      <ThumbsDown aria-hidden="true" />
                      Incorrect
                    </button>
                  </div>
                  {feedback ? <small style={{ width: "100%", color: "var(--accent-primary)" }}>{feedback}</small> : null}
                </div>
              </div>
            </Panel>
          </div>

          {result.routing_decision_summary ? (
            <Panel
              title="Routing & execution decision trace"
              subtitle="System-level explanation of DAG selection, budget allocation, avoided calls, and stopping criteria"
            >
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: "12px", fontSize: "13px" }}>
                <div>
                  <div className="eyebrow">COMPLEXITY & TASK SIGNALS</div>
                  <p style={{ marginTop: "4px" }}>
                    <strong>{result.routing_decision_summary.complexity_band}</strong>{" "}
                    ({result.routing_decision_summary.detected_task_types.join(", ")})
                  </p>
                  <ul style={{ marginTop: "4px", paddingLeft: "18px", color: "var(--text-secondary)" }}>
                    {result.routing_decision_summary.complexity_signals.map((sig) => (
                      <li key={sig}>{sig}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="eyebrow">ROUTING & BUDGET ALLOCATION</div>
                  <p style={{ marginTop: "4px" }}>
                    Components: <code>{result.routing_decision_summary.selected_components.join(" -> ")}</code>
                  </p>
                  <p style={{ marginTop: "4px", color: "var(--text-secondary)" }}>
                    {result.routing_decision_summary.budget_allocation}
                  </p>
                </div>
                <div>
                  <div className="eyebrow">AVOIDED MODEL CALLS & VERIFICATION</div>
                  <p style={{ marginTop: "4px", color: "var(--text-secondary)" }}>
                    {result.routing_decision_summary.avoided_calls_reason}
                  </p>
                  <p style={{ marginTop: "4px" }}>
                    Verification: <span className="mono">{result.routing_decision_summary.verification_outcome}</span>
                  </p>
                </div>
                <div>
                  <div className="eyebrow">ESCALATION & STOPPING</div>
                  <p style={{ marginTop: "4px", color: "var(--text-secondary)" }}>
                    Trigger: {result.routing_decision_summary.escalation_trigger}
                  </p>
                  {result.routing_decision_summary.strategy_changes.length > 0 ? (
                    <ul style={{ marginTop: "4px", paddingLeft: "18px", color: "var(--text-secondary)" }}>
                      {result.routing_decision_summary.strategy_changes.map((chg) => (
                        <li key={chg}>{chg}</li>
                      ))}
                    </ul>
                  ) : null}
                  <p style={{ marginTop: "4px" }}>
                    <strong>Stopped:</strong> {result.routing_decision_summary.final_stopping_reason}
                  </p>
                </div>
              </div>
            </Panel>
          ) : null}

          <Panel title="Measured execution telemetry" subtitle="Direct timings and token metadata reported by backend components">
            <div className="metric-grid">
              <MetricTile label="Model calls" value={String(result.model_calls)} detail={`of ${maxModelCalls} allowed`} tone="indigo" />
              <MetricTile label="Total latency" value={`${result.total_latency_ms.toFixed(2)} ms`} detail="Monotonic execution time" tone="teal" />
              <MetricTile
                label="Provider tokens"
                value={result.total_tokens === null ? (result.model_calls === 0 ? "0 (no model call)" : "Unknown") : String(result.total_tokens)}
                detail={
                  result.thinking_tokens !== null
                    ? `Includes ${result.thinking_tokens} thinking tokens`
                    : "Reported usage only"
                }
                tone="green"
              />
              <MetricTile label="Escalations" value={String(result.escalation_events.length)} detail={`Max ${maxEscalations} attempts`} tone="amber" />
            </div>
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                gap: "12px",
                marginTop: "14px",
                paddingTop: "12px",
                borderTop: "1px solid var(--border-subtle)",
                fontSize: "13px",
                color: "var(--text-secondary)",
              }}
            >
              <span>
                Cost:{" "}
                <strong style={{ color: "var(--text-primary)" }}>
                  {costCoverage?.complete ? (costCoverage.value === null ? "Unknown" : `$${costCoverage.value}`) : "Partially known"}
                </strong>{" "}
                ({result.cost_status})
              </span>
              <span>
                Status: <strong style={{ color: "var(--text-primary)" }}>{result.execution_status}</strong>
              </span>
              <span>
                Termination: <strong style={{ color: "var(--text-primary)" }}>{result.termination_reason}</strong>
              </span>
            </div>
          </Panel>
        </>
      ) : (
        <Panel>
          <div className="empty-state">
            <h3>Ready for offline-safe testing</h3>
            <p>
              Click <strong>Safe Arithmetic (247 * 36)</strong> above and press <strong>Run inference</strong> to execute a local
              deterministic DAG with zero external model calls.
            </p>
          </div>
        </Panel>
      )}
    </div>
  );
}
