import { useEffect, useState } from "react";
import {
  type DocumentSummaryDTO,
  type InferResponseDTO,
  type OptimizationPreference,
  fetchDocuments,
  runAdaptiveInference,
  submitRunFeedback,
  uploadDocumentFile,
} from "../lib/api";

const EXAMPLE_QUERIES = [
  { label: "Math (No LLM)", query: "Calculate 247 * 36" },
  { label: "Simple Factual", query: "What is the capital of France?" },
  {
    label: "Compound Doc + Math",
    query: "Based on the uploaded document, calculate 247 * 36 and summarize the key policy.",
  },
];

export function InferencePlayground() {
  const [query, setQuery] = useState("");
  const [preference, setPreference] = useState<OptimizationPreference>("balanced");
  const [docs, setDocs] = useState<DocumentSummaryDTO[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [imageBase64, setImageBase64] = useState<string | null>(null);
  const [imageMime, setImageMime] = useState<string | null>(null);
  const [imageName, setImageName] = useState<string | null>(null);

  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<InferResponseDTO | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchDocuments(controller.signal)
      .then((res) => setDocs(res.documents))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  const handleDocUpload = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    try {
      const uploaded = await uploadDocumentFile(file);
      const list = await fetchDocuments();
      setDocs(list.documents);
      setSelectedDocIds((prev) => Array.from(new Set([...prev, uploaded.document_id])));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed.");
    }
  };

  const handleImageChange = (file: File | undefined) => {
    if (!file) {
      setImageBase64(null);
      setImageMime(null);
      setImageName(null);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || "");
      const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
      setImageBase64(b64);
      setImageMime(file.type || "image/png");
      setImageName(file.name);
    };
    reader.readAsDataURL(file);
  };

  const handleRun = async () => {
    if (!query.trim()) return;
    setRunning(true);
    setError(null);
    setFeedbackMsg(null);
    try {
      const res = await runAdaptiveInference({
        query: query.trim(),
        optimization_preference: preference,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
        image_base64: imageBase64,
        image_content_type: imageMime,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Inference request failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleFeedback = async (isCorrect: boolean) => {
    if (!result) return;
    try {
      await submitRunFeedback(result.run_id, isCorrect);
      setFeedbackMsg(isCorrect ? "Recorded positive feedback." : "Recorded negative feedback.");
    } catch (err) {
      setFeedbackMsg(err instanceof Error ? err.message : "Feedback submission failed.");
    }
  };

  return (
    <section
      aria-labelledby="playground-heading"
      className="rounded-lg border border-slate-800 bg-slate-900 p-4 space-y-4"
    >
      <div>
        <h2 id="playground-heading" className="text-lg font-medium text-white">
          Adaptive Inference Playground (Phase 2)
        </h2>
        <p className="text-xs text-slate-400">
          Executes live DAG planning, deterministic/model nodes, verification, confidence, and escalation via /api/v1/infer.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {EXAMPLE_QUERIES.map((ex) => (
          <button
            key={ex.label}
            type="button"
            onClick={() => setQuery(ex.query)}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
          >
            {ex.label}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        <textarea
          aria-label="Inference query"
          rows={3}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Enter a query (e.g., Calculate 247 * 36, or ask about an uploaded document)..."
          className="w-full rounded border border-slate-700 bg-slate-950 p-2.5 text-sm text-slate-100 placeholder:text-slate-500"
        />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
          <label className="space-y-1 block">
            <span className="text-slate-400">Optimization Preference</span>
            <select
              aria-label="Optimization preference"
              value={preference}
              onChange={(e) => setPreference(e.target.value as OptimizationPreference)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
            >
              <option value="balanced">Balanced</option>
              <option value="speed">Speed</option>
              <option value="cost_efficiency">Cost Efficiency</option>
              <option value="reliability">Reliability</option>
            </select>
          </label>

          <label className="space-y-1 block">
            <span className="text-slate-400">Upload TXT/PDF Document</span>
            <input
              type="file"
              accept=".txt,.pdf"
              onChange={(e) => void handleDocUpload(e.target.files?.[0])}
              className="w-full text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-slate-800 file:px-2 file:py-1 file:text-xs file:text-slate-200"
            />
          </label>

          <label className="space-y-1 block">
            <span className="text-slate-400">Optional Image (PNG/JPEG)</span>
            <input
              type="file"
              accept="image/png,image/jpeg"
              onChange={(e) => handleImageChange(e.target.files?.[0])}
              className="w-full text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-slate-800 file:px-2 file:py-1 file:text-xs file:text-slate-200"
            />
            {imageName && <span className="text-emerald-400">Attached: {imageName}</span>}
          </label>
        </div>

        {docs.length > 0 && (
          <div className="text-xs space-y-1">
            <span className="text-slate-400">Scope to Indexed Documents:</span>
            <div className="flex flex-wrap gap-2">
              {docs.map((d) => {
                const checked = selectedDocIds.includes(d.document_id);
                return (
                  <label key={d.document_id} className="inline-flex items-center gap-1.5 rounded border border-slate-800 bg-slate-950 px-2 py-1 text-slate-300">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setSelectedDocIds((prev) =>
                          checked ? prev.filter((id) => id !== d.document_id) : [...prev, d.document_id],
                        )
                      }
                    />
                    <span>{d.filename}</span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        <button
          type="button"
          onClick={() => void handleRun()}
          disabled={running || !query.trim()}
          className="rounded bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {running ? "Executing Adaptive DAG..." : "Execute Inference"}
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded border border-red-800 bg-red-950/60 p-3 text-sm text-red-200">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4 border-t border-slate-800 pt-4 text-sm">
          <div className="rounded border border-slate-800 bg-slate-950 p-3 space-y-1">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Final Answer ({result.execution_status})</span>
              <span className="font-mono">run_id: {result.run_id}</span>
            </div>
            <p className="whitespace-pre-wrap text-slate-100">{result.final_answer ?? "No answer produced."}</p>
          </div>

          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div>
              <dt className="text-slate-400">Complexity</dt>
              <dd className="font-mono text-slate-100">
                {result.request_analysis.complexity_band} ({result.request_analysis.complexity_score})
              </dd>
            </div>
            <div>
              <dt className="text-slate-400">Confidence (Heuristic)</dt>
              <dd className="font-mono text-slate-100">
                {result.confidence.level} ({result.confidence.score ?? "unknown"})
              </dd>
            </div>
            <div>
              <dt className="text-slate-400">Latency / Model Calls</dt>
              <dd className="font-mono text-slate-100">
                {result.total_latency_ms} ms · {result.model_calls} call(s)
              </dd>
            </div>
            <div>
              <dt className="text-slate-400">Tokens / Cost Status</dt>
              <dd className="font-mono text-slate-100">
                {result.total_tokens ?? 0} tok · {result.cost_status}
              </dd>
            </div>
          </dl>

          <div className="text-xs space-y-1">
            <div className="text-slate-400">
              Capabilities: <span className="text-slate-200">{result.request_analysis.required_capabilities.join(", ")}</span>
            </div>
            <div className="text-slate-400">
              Termination: <span className="text-slate-200">{result.termination_reason}</span>
            </div>
          </div>

          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
              Generated Workflow DAG (rev {result.workflow_graph.revision})
            </h3>
            <p className="text-xs text-slate-400">{result.workflow_graph.rationale}</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {result.workflow_graph.nodes.map((node) => (
                <div key={node.node_id} className="rounded border border-slate-800 bg-slate-950 p-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-white">{node.node_id}</span>
                    <span className="font-mono text-emerald-400">{node.status}</span>
                  </div>
                  <div className="text-slate-400">Component: {node.component_id}</div>
                  {node.dependencies.length > 0 && (
                    <div className="text-slate-500">Deps: {node.dependencies.join(", ")}</div>
                  )}
                  {node.latency_ms !== null && (
                    <div className="text-slate-500">Duration: {node.latency_ms} ms</div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {result.verification_results.length > 0 && (
            <div className="space-y-1 text-xs">
              <h3 className="font-semibold uppercase tracking-wide text-slate-400">Verification</h3>
              {result.verification_results.map((v, idx) => (
                <div key={idx} className="text-slate-300">
                  <span className="font-mono">{v.check_name}</span>: {String(v.passed)} — {v.details}
                </div>
              ))}
            </div>
          )}

          {result.escalation_events.length > 0 && (
            <div className="space-y-1 text-xs">
              <h3 className="font-semibold uppercase tracking-wide text-amber-400">Escalations</h3>
              {result.escalation_events.map((esc) => (
                <div key={esc.attempt} className="text-amber-200">
                  Attempt {esc.attempt}: {esc.action_taken} (succeeded={String(esc.succeeded)})
                </div>
              ))}
            </div>
          )}

          <div className="flex items-center gap-2 text-xs pt-2 border-t border-slate-800">
            <span className="text-slate-400">Feedback:</span>
            <button
              type="button"
              onClick={() => void handleFeedback(true)}
              className="rounded border border-emerald-800 bg-emerald-950 px-2 py-1 text-emerald-200 hover:bg-emerald-900"
            >
              Correct
            </button>
            <button
              type="button"
              onClick={() => void handleFeedback(false)}
              className="rounded border border-red-800 bg-red-950 px-2 py-1 text-red-200 hover:bg-red-900"
            >
              Incorrect
            </button>
            {feedbackMsg && <span className="text-slate-300">{feedbackMsg}</span>}
          </div>
        </div>
      )}
    </section>
  );
}
