import type { ReactElement } from "react";
import { Play, X } from "lucide-react";

const guideItems = [
  {
    title: "1. What problem NeuroRoute solves",
    body: "Standard AI chat endpoints force every prompt through one fixed model. Sending simple arithmetic to a large reasoning model wastes latency and hidden thinking tokens, while sending strict formatting or grounded questions to a small model risks avoidable failures.",
  },
  {
    title: "2. What inference and adaptive routing mean",
    body: "Inference is executing an AI prompt or tool pipeline to produce an answer. Adaptive routing scores request complexity, modality, and formatting requirements in under a millisecond to pick the lightest valid execution path.",
  },
  {
    title: "3. What a DAG (Directed Acyclic Graph) is",
    body: "A DAG is a one-way execution blueprint with no loops. Independent branches (for example, document search and arithmetic calculation) can run in parallel before merging into a synthesis or verification step.",
  },
  {
    title: "4. Deterministic calculator vs AI models",
    body: "Symbolic math such as Calculate 247 * 36 routes directly to a safe AST Python evaluator without touching external AI models—producing an exact answer locally in milliseconds with 0 model calls and 0 quota usage.",
  },
  {
    title: "5. Verification, confidence, and escalation",
    body: "Task-aware checks validate deterministic math, strict JSON syntax, or retrieved document overlap. Confidence is an explicitly uncalibrated heuristic score (never a statistical probability). If a check fails, NeuroRoute can escalate within strict bounds.",
  },
  {
    title: "6. Execution budgets and benchmark fairness",
    body: "Every request caps model calls, duration, tokens, and escalation attempts. Benchmark comparisons only score identical supported cases side by side and separate vision coverage cleanly.",
  },
];

export function QuickStartModal({
  open,
  onClose,
  onLoadSafeDemo,
}: {
  open: boolean;
  onClose: () => void;
  onLoadSafeDemo: () => void;
}): ReactElement | null {
  if (!open) return null;

  return (
    <div className="modal-layer" role="dialog" aria-modal="true" aria-label="How NeuroRoute works">
      <button className="drawer-scrim" type="button" aria-label="Close guide" onClick={onClose} />
      <div className="modal-card">
        <header className="modal-card__header">
          <div>
            <div className="eyebrow">QUICK START GUIDE</div>
            <h2>How NeuroRoute works</h2>
          </div>
          <button type="button" className="btn-icon" aria-label="Close guide" onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </header>
        <div className="modal-card__body">
          <p style={{ margin: 0, color: "var(--text-secondary)", fontSize: "14px", lineHeight: 1.6 }}>
            NeuroRoute intelligently selects the right computational workflow for each request, avoiding unnecessary model usage while maintaining appropriate verification.
          </p>
          <div className="balanced-grid">
            {guideItems.map((item) => (
              <div
                key={item.title}
                style={{
                  padding: "14px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-elevated)",
                }}
              >
                <strong style={{ display: "block", marginBottom: "6px", fontSize: "14px", color: "var(--text-primary)" }}>
                  {item.title}
                </strong>
                <p style={{ margin: 0, fontSize: "13px", lineHeight: 1.55, color: "var(--text-secondary)" }}>
                  {item.body}
                </p>
              </div>
            ))}
          </div>
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "12px",
              paddingTop: "12px",
              borderTop: "1px solid var(--border-subtle)",
            }}
          >
            <span style={{ fontSize: "13px", color: "var(--text-secondary)" }}>
              Loading the safe example populates the input without calling any AI model automatically.
            </span>
            <button type="button" className="btn-primary" onClick={onLoadSafeDemo}>
              <Play aria-hidden="true" />
              Load safe arithmetic example
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
