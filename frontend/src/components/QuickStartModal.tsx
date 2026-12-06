import type { ReactElement } from "react";
import { Play, X } from "lucide-react";

type ModalNavPage = "overview" | "playground" | "workflow" | "models" | "benchmarks" | "history" | "architecture";

interface WalkthroughScenario {
  step: number;
  title: string;
  mode: "LIVE OFFLINE (0 API calls)" | "HISTORICAL" | "SIMULATED TEMP DB (0 API calls)";
  description: string;
  actionLabel: string;
  promptToLoad?: string;
  targetPage: ModalNavPage;
}

const judgeScenarios: WalkthroughScenario[] = [
  {
    step: 1,
    title: "Symbolic arithmetic offload",
    mode: "LIVE OFFLINE (0 API calls)",
    description: "Pre-fills Calculate 247 * 36 -> runs AST calculator locally (0 model calls, 8892 verified).",
    actionLabel: "Load symbolic math",
    promptToLoad: "Calculate 247 * 36",
    targetPage: "playground",
  },
  {
    step: 2,
    title: "Natural-language arithmetic offload",
    mode: "LIVE OFFLINE (0 API calls)",
    description: "Pre-fills What is 15 percent of 2400? -> safe NL parser compiles to AST (0 model calls, 360).",
    actionLabel: "Load NL arithmetic",
    promptToLoad: "What is 15 percent of 2400?",
    targetPage: "playground",
  },
  {
    step: 3,
    title: "Ambiguous / rate guard inspection",
    mode: "LIVE OFFLINE (0 API calls)",
    description: "Inspect historical budget limit run (0 model calls) or review ambiguous prompt rejection rules.",
    actionLabel: "Open History",
    targetPage: "history",
  },
  {
    step: 4,
    title: "Historical DAG & MAX_TOKENS trace",
    mode: "HISTORICAL",
    description: "Inspect persisted React Flow DAGs, historical legacy partial labels, and escalation revisions.",
    actionLabel: "Open Workflow Explorer",
    targetPage: "workflow",
  },
  {
    step: 5,
    title: "3-Pipeline benchmark comparison & trade-offs",
    mode: "HISTORICAL",
    description: "Compare fixed_lightweight, fixed_advanced, and adaptive across the 3 saved live sessions.",
    actionLabel: "Open Benchmark Lab",
    targetPage: "benchmarks",
  },
  {
    step: 6,
    title: "6-Step feedback optimization lifecycle",
    mode: "SIMULATED TEMP DB (0 API calls)",
    description: "Run isolated in-memory SQLite optimizer evaluation inside Model Registry with 0 prod DB writes.",
    actionLabel: "Open Model Registry",
    targetPage: "models",
  },
  {
    step: 7,
    title: "System architecture & AST safety boundaries",
    mode: "LIVE OFFLINE (0 API calls)",
    description: "Inspect complexity weights, allowlisted tools, bounded escalation policy matrix, and limitations.",
    actionLabel: "Open Architecture",
    targetPage: "architecture",
  },
];

const guideItems = [
  {
    title: "1. What problem NeuroRoute solves",
    body: "Standard AI chat endpoints force every prompt through one fixed model. Sending simple or natural-language arithmetic to a reasoning LLM wastes tokens and thinking overhead, while sending strict JSON or grounded tasks to small models risks preventable failures.",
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
    body: "Symbolic math and unambiguous natural-language arithmetic (e.g. Divide 144 by 12, What is 15 percent of 2400?) compile to a safe AST Python evaluator without touching external AI models—0 model calls and 0 quota usage.",
  },
  {
    title: "5. Verification, confidence, and escalation",
    body: "Task-aware checks validate deterministic math, strict JSON syntax, or retrieved document overlap. Confidence is an explicitly uncalibrated heuristic score. MAX_TOKENS truncation and failed checks trigger failure-aware escalation without repeating identical strategies.",
  },
  {
    title: "6. Execution budgets and benchmark fairness",
    body: "Every request caps model calls, duration, tokens, and escalation attempts. Benchmark comparisons only score identical supported cases side by side and separate vision coverage cleanly.",
  },
];

function badgeTone(mode: WalkthroughScenario["mode"]): string {
  if (mode === "HISTORICAL") return "badge-tag badge-tag--indigo";
  if (mode === "SIMULATED TEMP DB (0 API calls)") return "badge-tag badge-tag--teal";
  return "badge-tag badge-tag--teal";
}

export function QuickStartModal({
  open,
  onClose,
  onLoadSafeDemo,
  onSelectScenario,
}: {
  open: boolean;
  onClose: () => void;
  onLoadSafeDemo: () => void;
  onSelectScenario?: (page: ModalNavPage, prompt?: string) => void;
}): ReactElement | null {
  if (!open) return null;

  return (
    <div className="modal-layer" role="dialog" aria-modal="true" aria-label="How NeuroRoute works">
      <button className="drawer-scrim" type="button" aria-label="Close guide" onClick={onClose} />
      <div className="modal-card">
        <header className="modal-card__header">
          <div>
            <div className="eyebrow">QUICK START & JUDGE WALKTHROUGH</div>
            <h2>How NeuroRoute works</h2>
          </div>
          <button type="button" className="btn-icon" aria-label="Close guide" onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </header>
        <div className="modal-card__body">
          <p style={{ margin: 0, color: "var(--text-secondary)", fontSize: "14px", lineHeight: 1.6 }}>
            Guided 7-scenario judge walkthrough with explicit offline, historical, and isolated temp-DB simulation badges. No scenario triggers an external provider call automatically.
          </p>

          <div className="stack-sm">
            <div className="eyebrow">7-SCENARIO GUIDED JUDGE WALKTHROUGH</div>
            <div style={{ display: "grid", gap: "8px" }}>
              {judgeScenarios.map((scenario) => (
                <div
                  key={scenario.step}
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: "10px",
                    padding: "10px 12px",
                    borderRadius: "6px",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-elevated)",
                  }}
                >
                  <div style={{ flex: "1 1 280px" }}>
                    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "8px", marginBottom: "3px" }}>
                      <strong style={{ fontSize: "13px", color: "var(--text-primary)" }}>
                        {scenario.step}. {scenario.title}
                      </strong>
                      <span className={badgeTone(scenario.mode)}>{scenario.mode}</span>
                    </div>
                    <p style={{ margin: 0, fontSize: "12px", color: "var(--text-secondary)", lineHeight: 1.45 }}>
                      {scenario.description}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => {
                      if (onSelectScenario) {
                        onSelectScenario(scenario.targetPage, scenario.promptToLoad);
                      } else if (scenario.promptToLoad) {
                        onLoadSafeDemo();
                      } else {
                        onClose();
                      }
                    }}
                  >
                    {scenario.actionLabel}
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="balanced-grid">
            {guideItems.map((item) => (
              <div
                key={item.title}
                style={{
                  padding: "12px",
                  borderRadius: "6px",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-elevated)",
                }}
              >
                <strong style={{ display: "block", marginBottom: "4px", fontSize: "13px", color: "var(--text-primary)" }}>
                  {item.title}
                </strong>
                <p style={{ margin: 0, fontSize: "12px", lineHeight: 1.5, color: "var(--text-secondary)" }}>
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
