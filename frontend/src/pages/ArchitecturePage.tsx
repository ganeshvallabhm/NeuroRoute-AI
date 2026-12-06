import type { ReactElement } from "react";
import { CheckCircle2, Cpu, ShieldAlert } from "lucide-react";
import { PageIntro, Panel } from "../components/ui";

const pipelineStages = [
  {
    num: "01",
    title: "Input",
    detail: "Validates prompt bounds, attached PDF/TXT document IDs, PNG/JPEG payload limits, preference mode, and resource budgets.",
  },
  {
    num: "02",
    title: "Complexity Estimator",
    detail: "Deterministic heuristic_rules_v1 analyzer (not trained RL) scoring 8 signals into 5 complexity bands in under 1 ms.",
  },
  {
    num: "03",
    title: "DAG Planner",
    detail: "Composes bespoke node/edge workflows verified against component allowlists, $node.field contracts, and Kahn cycle checks.",
  },
  {
    num: "04",
    title: "Async Executor",
    detail: "Runs dependency-free parallel branches concurrently via asyncio.gather while enforcing atomic call/time/token reservations.",
  },
  {
    num: "05",
    title: "Verification",
    detail: "Applies arithmetic decimal equality, lexical citation overlap, strict raw JSON parsing, vision checks, or optional model verification.",
  },
  {
    num: "06",
    title: "Stopping / Escalation",
    detail: "Stops early when deterministic checks suffice, reuses completed synthesis when only verifier failed, or escalates within caps.",
  },
  {
    num: "07",
    title: "Telemetry",
    detail: "Persists redacted DAG revisions, timings, thinking tokens, separated cost coverage, and feedback stats across isolated SQLite WAL DBs.",
  },
];

const selectorCapabilities = [
  {
    title: "Deterministic Calculator (tool.calculator)",
    desc: "Selected automatically without any LLM when a prompt is pure symbolic math; AST-parsed with zero eval() or exec().",
  },
  {
    title: "Lightweight Model (model.lightweight)",
    desc: "Fast, low-token slot (gemini-3.5-flash-lite) for straightforward lookups, worded math fallback, or speed-optimized synthesis.",
  },
  {
    title: "Advanced Model (model.advanced)",
    desc: "Higher-capability reasoning slot (gemini-3-flash-preview) selected for multi-step analysis, compound tasks, strict JSON discipline, or escalations.",
  },
  {
    title: "Document Ingestion & TF-IDF (tool.tfidf_retriever)",
    desc: "Validates PDF/TXT files into overlapping chunks and ranks passages via pure-Python lexical TF-IDF cosine similarity (no dense embeddings).",
  },
  {
    title: "Vision Handler (tool.vision_handler)",
    desc: "Verifies PNG/JPEG headers and pixel bounds before invoking the vision slot; strips raw base64 payloads before telemetry storage.",
  },
  {
    title: "Task Verifier (model.verifier)",
    desc: "Invoked selectively for high-risk, compound, or reliability-mode requests when deterministic checks cannot certify correctness alone.",
  },
];

export function ArchitecturePage(): ReactElement {
  return (
    <div className="page-stack">
      <PageIntro
        eyebrow="SYSTEM ARCHITECTURE · SNH-AI-02"
        title="Architecture"
        description="End-to-end adaptive inference control plane, dynamic component selection, and disclosed system boundaries."
      />

      <Panel
        title="Adaptive inference pipeline"
        subtitle="Input → Complexity Estimator → DAG Planner → Async Executor → Verification → Stopping/Escalation → Telemetry"
      >
        <div className="arch-flow" aria-label="Adaptive inference pipeline diagram">
          {pipelineStages.map((stage) => (
            <div className="arch-stage" key={stage.num}>
              <span className="arch-stage__num">{stage.num}</span>
              <strong>{stage.title}</strong>
              <p>{stage.detail}</p>
            </div>
          ))}
        </div>
      </Panel>

      <Panel
        title="How the executor selects or combines components"
        subtitle="DAG composition rules combine deterministic tooling with provider-independent LLM slots"
      >
        <div className="balanced-grid">
          {selectorCapabilities.map((item) => (
            <div
              key={item.title}
              style={{
                padding: "14px",
                borderRadius: "6px",
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-elevated)",
              }}
            >
              <strong style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "14px", marginBottom: "6px" }}>
                <Cpu aria-hidden="true" style={{ width: 15, height: 15, color: "var(--accent-primary)" }} />
                {item.title}
              </strong>
              <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.55, color: "var(--text-secondary)" }}>
                {item.desc}
              </p>
            </div>
          ))}
        </div>
      </Panel>

      <div className="balanced-grid">
        <Panel title="Implemented today" subtitle="Verified production capabilities in this repository">
          <ul style={{ margin: 0, paddingLeft: "18px", display: "flex", flexDirection: "column", gap: "8px", fontSize: "14px", color: "var(--text-secondary)" }}>
            <li><CheckCircle2 aria-hidden="true" style={{ width: 14, height: 14, color: "var(--status-success)", verticalAlign: "middle", marginRight: "6px" }} />Rule-based 8-signal complexity & modality estimator (explicitly not ML/RL).</li>
            <li>Dynamic DAG composition with Kahn cycle detection & strict component allowlist.</li>
            <li>Zero-LLM AST calculator, PDF/TXT ingestion, lexical TF-IDF retriever, and bounded PNG/JPEG vision validation.</li>
            <li>Atomic async budgets, bounded escalation with synthesis reuse, and non-retryable HTTP 429 protection.</li>
            <li>Dual isolated SQLite WAL databases and offline-graded three-pipeline Benchmark Lab.</li>
          </ul>
        </Panel>

        <Panel title="Planned future improvements" subtitle="Out-of-scope enhancements for post-hackathon iterations">
          <ul style={{ margin: 0, paddingLeft: "18px", display: "flex", flexDirection: "column", gap: "8px", fontSize: "14px", color: "var(--text-secondary)" }}>
            <li>Normalize worded arithmetic phrases (such as &ldquo;Divide 144 by 12&rdquo;) cleanly into local AST nodes.</li>
            <li>Route verifier checks to an independent model family (such as local Ollama or Groq) separate from advanced synthesis.</li>
            <li>Add optional hybrid dense vector retrieval alongside lexical TF-IDF when memory allows.</li>
            <li>Accumulate live human feedback across multi-session workloads and complete all 60 pairs of the full suite on higher API quota.</li>
          </ul>
        </Panel>
      </div>

      <Panel
        title="Known deployment limitations"
        subtitle="Explicit engineering boundaries preserved for technical transparency"
      >
        <ul style={{ margin: 0, paddingLeft: "20px", display: "flex", flexDirection: "column", gap: "8px", fontSize: "14px", color: "var(--text-secondary)", lineHeight: 1.55 }}>
          <li>
            <ShieldAlert aria-hidden="true" style={{ width: 15, height: 15, color: "var(--status-warning)", verticalAlign: "middle", marginRight: "6px" }} />
            <strong>Heuristic, uncalibrated confidence:</strong> Confidence scores are rule-weighted observables (<code>is_heuristic=True</code>), not calibrated statistical probabilities.
          </li>
          <li><strong>Lexical TF-IDF retrieval:</strong> Pure-Python lexical matching rather than semantic embeddings or PDF OCR.</li>
          <li><strong>Shared model for advanced & verifier slots:</strong> Both currently point to <code>gemini-3-flash-preview</code>, so LLM verifier agreement is not cross-family proof.</li>
          <li><strong>Best-effort mid-flight token limits:</strong> Provider-side token counts reconcile after response arrival rather than terminating mid-stream.</li>
          <li><strong>Local prototype scope:</strong> Runs locally without public authentication or multi-tenant isolation.</li>
          <li><strong>Untested live cross-run feedback learning:</strong> <code>RoutingOptimizer</code> is unit/integration-mock tested only; live SQLite stores currently contain 0 feedback rows.</li>
          <li><strong>Partial full benchmark coverage:</strong> The 20-case full evaluation halted cleanly at 17/60 pairs due to Gemini free-tier HTTP 429 quota exhaustion.</li>
        </ul>
      </Panel>
    </div>
  );
}
