import { lazy, Suspense, useEffect, useState, type ReactElement } from "react";
import {
  fetchRunWorkflow,
  fetchTelemetryRuns,
  isRequestAbortError,
  type ConfidenceReportDTO,
  type RoutingDecisionSummaryDTO,
  type TelemetryRunDTO,
  type WorkflowGraphDTO,
  type WorkflowNodeDTO,
} from "../lib/api";
import { InlineNotice, PageIntro, Panel, StatePill } from "../components/ui";

const WorkflowCanvas = lazy(() =>
  import("../components/WorkflowCanvas").then((module) => ({ default: module.WorkflowCanvas })),
);

export function WorkflowPage({ initialRunId }: { initialRunId?: string | null }): ReactElement {
  const [runs, setRuns] = useState<TelemetryRunDTO[]>([]);
  const [selectedRun, setSelectedRun] = useState<string | null>(initialRunId ?? null);
  const [workflow, setWorkflow] = useState<{
    workflow_graph: WorkflowGraphDTO | null;
    graph_revisions: WorkflowGraphDTO[];
    confidence: ConfidenceReportDTO | null;
    termination_reason: string;
    decision_summary?: RoutingDecisionSummaryDTO | null;
  } | null>(null);
  const [revisionIndex, setRevisionIndex] = useState<number>(0);
  const [selectedNode, setSelectedNode] = useState<WorkflowNodeDTO | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialRunId) setSelectedRun(initialRunId);
  }, [initialRunId]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTelemetryRuns(100, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return;
        setRuns(response.runs);
        const inferRuns = response.runs.filter((run) => run.endpoint === "/api/v1/infer");
        if (!selectedRun && inferRuns[0]) {
          setSelectedRun(inferRuns[0].run_id);
        }
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Unable to load execution history.");
        }
      });
    return () => controller.abort();
  }, [selectedRun]);

  useEffect(() => {
    if (!selectedRun) return;
    const controller = new AbortController();
    setError(null);
    setSelectedNode(null);
    void fetchRunWorkflow(selectedRun, controller.signal)
      .then((value) => {
        if (controller.signal.aborted) return;
        const rawRevisions = value.graph_revisions.length > 0 ? value.graph_revisions : [value.workflow_graph];
        const finalGraph = value.workflow_graph;
        const mergedRevisions = rawRevisions.map((rev, idx) =>
          idx === rawRevisions.length - 1 && rev.revision === finalGraph.revision ? finalGraph : rev,
        );
        if (!mergedRevisions.some((rev) => rev.revision === finalGraph.revision)) {
          mergedRevisions.push(finalGraph);
        }
        setWorkflow({
          workflow_graph: finalGraph,
          graph_revisions: mergedRevisions,
          confidence: value.confidence,
          termination_reason: value.termination_reason,
          decision_summary: value.decision_summary ?? null,
        });
        setRevisionIndex(mergedRevisions.length - 1);
      })
      .catch((err) => {
        if (!isRequestAbortError(err) && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Unable to load workflow.");
        }
      });
    return () => controller.abort();
  }, [selectedRun]);

  const inferRuns = runs.filter((run) => run.endpoint === "/api/v1/infer");
  const activeGraph = workflow
    ? workflow.graph_revisions[revisionIndex] ?? workflow.workflow_graph
    : null;

  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="DAG INSPECTOR · EXECUTION GRAPH"
        title="Workflow Explorer"
        description="Inspect dynamically planned execution graphs, historical runs, graph revisions, and node dependencies."
      />

      <InlineNotice tone="info">
        <strong>What is a DAG?</strong> A Directed Acyclic Graph (DAG) is a one-way execution plan with no loops. Each box is
        an allowlisted tool or model component, arrows show data dependencies, and parallel branches execute together before merging.
      </InlineNotice>

      {error ? <InlineNotice tone="warning" role="alert">{error}</InlineNotice> : null}

      <Panel title="Run & revision selection" subtitle="Select any persisted adaptive inference run to inspect its exact DAG">
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", gap: "14px" }}>
          <label className="form-field" style={{ flex: "1 1 320px" }}>
            <span className="form-field__label">Persisted inference run</span>
            <select
              className="select-control"
              aria-label="Select inference run"
              value={selectedRun ?? ""}
              onChange={(event) => setSelectedRun(event.target.value)}
            >
              <option value="">Select a run</option>
              {inferRuns.map((run) => (
                <option value={run.run_id} key={run.run_id}>
                  {run.run_id.slice(0, 12)} · {run.status} · {run.request_summary.slice(0, 48)}
                </option>
              ))}
            </select>
          </label>

          {workflow && workflow.graph_revisions.length > 1 ? (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
              {workflow.graph_revisions.map((rev, idx) => (
                <button
                  key={`${rev.graph_id}-${idx}`}
                  type="button"
                  className={idx === revisionIndex ? "btn-primary btn-sm" : "btn-secondary btn-sm"}
                  onClick={() => {
                    setRevisionIndex(idx);
                    setSelectedNode(null);
                  }}
                >
                  Revision {rev.revision} ({rev.nodes.length} nodes)
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </Panel>

      <Panel
        title="Computational workflow graph"
        subtitle={
          activeGraph
            ? `Graph ${activeGraph.graph_id} · revision ${activeGraph.revision} · click any node to inspect details`
            : "Zoom, pan, and click nodes to inspect dependencies"
        }
        action={activeGraph ? <span className="badge-tag badge-tag--teal">{activeGraph.nodes.length} nodes</span> : undefined}
      >
        {activeGraph ? (
          <Suspense fallback={<div className="empty-state"><p>Preparing graph renderer…</p></div>}>
            <WorkflowCanvas graph={activeGraph} onSelectNode={setSelectedNode} />
          </Suspense>
        ) : (
          <div className="empty-state">
            <h3>No workflow selected</h3>
            <p>Choose a persisted inference run above or run an arithmetic query in Inference Playground.</p>
          </div>
        )}

        <div className="graph-legend" aria-label="Workflow graph legend">
          <span className="graph-legend__item">
            <span className="legend-dot" style={{ background: "var(--accent-primary)" }} />
            Deterministic Calculator
          </span>
          <span className="graph-legend__item">
            <span className="legend-dot" style={{ background: "var(--status-info)" }} />
            TF-IDF Retrieval
          </span>
          <span className="graph-legend__item">
            <span className="legend-dot" style={{ background: "var(--status-success)" }} />
            Lightweight Model
          </span>
          <span className="graph-legend__item">
            <span className="legend-dot" style={{ background: "var(--accent-secondary)" }} />
            Advanced / Verifier
          </span>
          <span className="graph-legend__item">
            <span className="legend-dot" style={{ background: "var(--status-warning)" }} />
            Vision
          </span>
          <span className="graph-legend__item">Dashed animated edge = Verification / Escalation</span>
        </div>
      </Panel>

      <div className="balanced-grid">
        <Panel
          title={selectedNode ? `Node Inspector · ${selectedNode.node_id}` : "Node Inspector"}
          subtitle={selectedNode ? selectedNode.component_id : "Click any node in the graph above to view exact metadata"}
          action={selectedNode ? <StatePill state={selectedNode.status} /> : undefined}
        >
          {selectedNode ? (
            <div className="stack-sm" style={{ fontSize: "14px" }}>
              <div>
                <strong>Latency:</strong>{" "}
                <code>{selectedNode.latency_ms === null ? "Unavailable" : `${selectedNode.latency_ms} ms`}</code>
              </div>
              <div>
                <strong>Dependencies:</strong>{" "}
                {selectedNode.dependencies.length > 0
                  ? selectedNode.dependencies.map((dep) => (
                      <code key={dep} style={{ marginRight: "6px" }}>{dep}</code>
                    ))
                  : "None (root node)"}
              </div>
              <div>
                <strong>Required capabilities:</strong>{" "}
                {selectedNode.required_capabilities.join(", ") || "None listed"}
              </div>
              <div>
                <strong>Node message:</strong>{" "}
                {selectedNode.error_message
                  ?? (selectedNode.status === "completed"
                    ? "Completed cleanly with no node errors."
                    : `Node state: ${selectedNode.status} (planned stage before completion).`)}
              </div>
            </div>
          ) : (
            <div className="empty-state">
              <h3>No node selected</h3>
              <p>Select a node card in the canvas to inspect its status, dependencies, and latency.</p>
            </div>
          )}
        </Panel>

        <Panel
          title="Execution rationale & stopping"
          subtitle="Why this DAG topology was built and how it terminated"
        >
          {workflow && activeGraph ? (
            <div className="stack-sm" style={{ fontSize: "14px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
              <div>
                <strong style={{ color: "var(--text-primary)" }}>Planner rationale:</strong>{" "}
                {activeGraph.rationale || "Adaptive DAG composition."}
              </div>
              <div>
                <strong style={{ color: "var(--text-primary)" }}>Termination reason:</strong>{" "}
                {workflow.termination_reason}
              </div>
              <div>
                <strong style={{ color: "var(--text-primary)" }}>Heuristic confidence:</strong>{" "}
                {workflow.confidence
                  ? `${workflow.confidence.score === null ? "unverified" : workflow.confidence.score} (${workflow.confidence.level})`
                  : "Unavailable"}
              </div>
              {workflow.decision_summary ? (
                <div style={{ marginTop: "8px", paddingTop: "8px", borderTop: "1px solid var(--border-subtle)" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
                    <strong style={{ color: "var(--text-primary)" }}>Routing decision summary:</strong>
                    {workflow.decision_summary.is_legacy_partial ? (
                      <span className="badge-tag badge-tag--indigo">Legacy historical row (partial metadata)</span>
                    ) : null}
                  </div>
                  <div>Band: <code>{workflow.decision_summary.complexity_band}</code> · Tasks: {workflow.decision_summary.detected_task_types.join(", ")}</div>
                  <div>Budget allocation: {workflow.decision_summary.budget_allocation}</div>
                  <div>Avoided calls: {workflow.decision_summary.avoided_calls_reason}</div>
                  <div>Verification: {workflow.decision_summary.verification_outcome}</div>
                  <div>Escalation trigger: {workflow.decision_summary.escalation_trigger}</div>
                  <div>Stopping decision: {workflow.decision_summary.final_stopping_reason}</div>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="empty-state">
              <h3>No run details loaded</h3>
              <p>Select a run from the list above to inspect workflow rationale and termination metadata.</p>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
