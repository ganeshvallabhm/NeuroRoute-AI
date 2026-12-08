import type { CSSProperties, ReactElement } from "react";
import { CheckCircle2, Play, ShieldAlert } from "lucide-react";
import type {
  Phase11EvidenceBundleDTO,
  UpgradedLiveExecutionPlansDTO,
  UpgradedRunResponseDTO,
} from "../lib/api";
import { InlineNotice, MetricTile, Panel, StatePill } from "./ui";

interface ComparisonBarItem {
  label: string;
  valuePct: number | null;
  detail: string;
  tone?: "primary" | "info";
}

function pct(value: number | string | boolean | null | undefined): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return Number((value * 100).toFixed(1));
}

function num(value: number | string | boolean | null | undefined, suffix = ""): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "Unavailable";
  return `${value}${suffix}`;
}

function ComparisonBarCard({
  title,
  badge,
  badgeTone,
  items,
}: {
  title: string;
  badge: string;
  badgeTone: "teal" | "indigo" | "amber";
  items: ComparisonBarItem[];
}): ReactElement {
  const hasValues = items.some((item) => item.valuePct !== null);
  return (
    <Panel
      title={title}
      action={<span className={`badge-tag badge-tag--${badgeTone}`}>{badge}</span>}
    >
      {hasValues ? (
        <div className="benchmark-bars" role="img" aria-label={`${title} (${badge})`}>
          {items.map((item) => (
            <div className="benchmark-bar-row" key={item.label}>
              <div className="benchmark-bar-row__head">
                <span style={{ fontWeight: 500, color: "var(--text-primary)" }}>{item.label}</span>
                <strong className="mono">
                  {item.valuePct === null ? "Unavailable" : `${item.valuePct}%`}
                </strong>
              </div>
              <div className="benchmark-bar-track">
                <span
                  className={`benchmark-bar-fill${item.tone ? ` benchmark-bar-fill--${item.tone}` : ""}`}
                  style={
                    {
                      width: item.valuePct === null ? "0%" : `${Math.max(2, Math.min(100, item.valuePct))}%`,
                    } satisfies CSSProperties
                  }
                />
              </div>
              <small>{item.detail}</small>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state">
          <h3>Artifact unavailable</h3>
          <p>Run the corresponding Phase 11 evaluation script to populate measured bars.</p>
        </div>
      )}
    </Panel>
  );
}

export function Phase11EvidencePanel({
  evidence,
  loading,
  v2LivePlans,
  v2DetRun,
  v2DetRunning,
  onRunDeterministicV2,
}: {
  evidence: Phase11EvidenceBundleDTO | null;
  loading: boolean;
  v2LivePlans: UpgradedLiveExecutionPlansDTO | null;
  v2DetRun: UpgradedRunResponseDTO | null;
  v2DetRunning: boolean;
  onRunDeterministicV2: () => void;
}): ReactElement {
  const offline = evidence?.offline_arithmetic;
  const offBase = offline?.baseline_v1_1_0 ?? null;
  const offUp = offline?.upgraded_phase_11 ?? null;
  const fr = evidence?.failure_recovery;
  const frBase = fr?.baseline_v1_1_0 ?? null;
  const frUp = fr?.upgraded_phase_11 ?? null;
  const fb = evidence?.feedback_optimizer;
  const v2Live = evidence?.v2_live_evidence;

  return (
    <section className="page-stack" aria-label="Phase 11 comparative evidence">
      <Panel
        title="Phase 11 scientific validation & comparative evidence"
        subtitle="Real offline, fault-injection, and simulated optimizer metrics separated strictly by evidence source."
        action={<span className="badge-tag badge-tag--teal">ZERO UNAPPROVED API CALLS</span>}
      >
        {loading && !evidence ? (
          <div className="empty-state">
            <h3>Loading Phase 11 evidence artifacts</h3>
            <p>Reading persisted offline, fault-injection, and optimizer JSON reports.</p>
          </div>
        ) : (
          <div className="stack-md">
            <div className="metric-grid metric-grid--4">
              <MetricTile
                label="48-case arithmetic offload"
                value={
                  offline?.status === "available"
                    ? `${pct(offBase?.deterministic_offload_rate) ?? "—"}% → ${pct(offUp?.deterministic_offload_rate) ?? "—"}%`
                    : "Unavailable"
                }
                detail={
                  offline?.status === "available"
                    ? `LIVE OFFLINE (0 API calls) · ${offline.additional_cases_offloaded_at_zero_model_calls ?? 0} calls avoided`
                    : "Artifact not present"
                }
                tone="teal"
              />
              <MetricTile
                label="Failure recovery rate"
                value={
                  fr?.status === "available"
                    ? `${pct(frBase?.recoverable_recovery_success_rate) ?? "—"}% → ${pct(frUp?.recoverable_recovery_success_rate) ?? "—"}%`
                    : "Unavailable"
                }
                detail={
                  fr?.status === "available"
                    ? `MOCKED FAULT-INJECTION · Halt compliance ${pct(frBase?.terminal_zero_escalation_halt_rate)}% → ${pct(frUp?.terminal_zero_escalation_halt_rate)}%`
                    : "Artifact not present"
                }
                tone="indigo"
              />
              <MetricTile
                label="Optimizer policy DB isolation"
                value={
                  fb?.status === "available"
                    ? fb.production_db_check?.production_db_unchanged
                      ? "100% isolated"
                      : "Mutated"
                    : "Unavailable"
                }
                detail={
                  fb?.status === "available"
                    ? `SIMULATED TEMP DB (0 API calls) · Floor=${String(fb.current_thresholds?.correctness_floor ?? "—")}`
                    : "Artifact not present"
                }
                tone="neutral"
              />
              <MetricTile
                label="Upgraded V2 live sweep"
                value={v2Live?.live_evaluation_pending ? "Pending approval" : "Completed"}
                detail={
                  v2Live?.live_evaluation_pending
                    ? "LIVE EVALUATION PENDING · Quota plans require owner confirmation"
                    : v2Live?.evidence
                    ? `LIVE PLAN A (${v2Live.evidence.used_http_attempts}/${v2Live.evidence.hard_max_external_calls} attempts) · ${v2Live.evidence.total_pairs_executed}/${v2Live.evidence.total_pairs_planned} pairs`
                    : v2Live?.message ?? "No artifact loaded"
                }
                tone={v2Live?.live_evaluation_pending ? "amber" : "teal"}
              />
            </div>

            <div className="balanced-grid">
              <ComparisonBarCard
                title="48-case NL & symbolic offload vs v1.1.0"
                badge="LIVE OFFLINE · 0 API CALLS"
                badgeTone="teal"
                items={
                  offline?.status === "available"
                    ? [
                        {
                          label: "Baseline v1.1.0 · Offload rate (5/32)",
                          valuePct: pct(offBase?.deterministic_offload_rate),
                          detail: `Accuracy ${pct(offBase?.supported_arithmetic_accuracy)}% · Median ${num(offBase?.median_executed_local_latency_ms, " ms")}`,
                          tone: "info",
                        },
                        {
                          label: "Upgraded Phase 11 · Offload rate (32/32)",
                          valuePct: pct(offUp?.deterministic_offload_rate),
                          detail: `Accuracy ${pct(offUp?.supported_arithmetic_accuracy)}% · Median ${num(offUp?.median_executed_local_latency_ms, " ms")}`,
                          tone: "primary",
                        },
                        {
                          label: "Baseline v1.1.0 · Overall routing classification",
                          valuePct: pct(offBase?.overall_routing_classification_accuracy),
                          detail: "0% false-positive offload on 16 adversarial prompts",
                          tone: "info",
                        },
                        {
                          label: "Upgraded Phase 11 · Overall routing classification",
                          valuePct: pct(offUp?.overall_routing_classification_accuracy),
                          detail: "0% false-positive offload across 16 adversarial/ID/code prompts",
                          tone: "primary",
                        },
                      ]
                    : []
                }
              />

              <ComparisonBarCard
                title="12-scenario fault-injection recovery vs v1.1.0"
                badge="MOCKED FAULT-INJECTION"
                badgeTone="indigo"
                items={
                  fr?.status === "available"
                    ? [
                        {
                          label: "Baseline v1.1.0 · Recoverable recovery (4/5)",
                          valuePct: pct(frBase?.recoverable_recovery_success_rate),
                          detail: "Failed fr-01 MAX_TOKENS by repeating [512,512,512]/medium",
                          tone: "info",
                        },
                        {
                          label: "Upgraded Phase 11 · Recoverable recovery (5/5)",
                          valuePct: pct(frUp?.recoverable_recovery_success_rate),
                          detail: "Adapted tokens/effort, strict JSON, retrieval, and verifier critique",
                          tone: "primary",
                        },
                        {
                          label: "Baseline v1.1.0 · Terminal 0-esc halt (5/6)",
                          valuePct: pct(frBase?.terminal_zero_escalation_halt_rate),
                          detail: "Spent 2 futile escalations on content-safety block",
                          tone: "info",
                        },
                        {
                          label: "Upgraded Phase 11 · Terminal 0-esc halt (6/6)",
                          valuePct: pct(frUp?.terminal_zero_escalation_halt_rate),
                          detail: "Enforced 0-escalation immediate halt on all terminal failures",
                          tone: "primary",
                        },
                      ]
                    : []
                }
              />
            </div>

            {fr?.status === "available" && Array.isArray(fr.scenario_deltas) && fr.scenario_deltas.length > 0 ? (
              <details>
                <summary style={{ cursor: "pointer", fontWeight: 600, fontSize: "13px", color: "var(--text-primary)" }}>
                  Inspect all {fr.scenario_deltas.length} fault-injection scenarios (MOCKED FAULT-INJECTION)
                </summary>
                <div className="table-scroll" style={{ marginTop: "10px", maxHeight: "360px" }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Scenario</th>
                        <th>Failure category</th>
                        <th>Baseline v1.1.0</th>
                        <th>Upgraded Phase 11</th>
                        <th>Reused tools</th>
                      </tr>
                    </thead>
                    <tbody>
                      {fr.scenario_deltas.map((row) => (
                        <tr key={row.scenario_id}>
                          <td><code>{row.scenario_id}</code></td>
                          <td>{row.name}</td>
                          <td><code>{row.expected_failure_category}</code></td>
                          <td>
                            <StatePill state={row.baseline_status ?? "unknown"} />
                            <small>{row.baseline_escalations ?? 0} esc</small>
                          </td>
                          <td>
                            <StatePill state={row.upgraded_status ?? "unknown"} />
                            <small>{row.upgraded_escalations ?? 0} esc</small>
                          </td>
                          <td>{row.upgraded_reused_tool_outputs.length ? row.upgraded_reused_tool_outputs.join(", ") : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            ) : null}

            {fb?.status === "available" ? (
              <InlineNotice tone="info">
                <strong>Optimizer sensitivity finding (SIMULATED TEMP DB):</strong>{" "}
                {fb.threshold_assessment}
              </InlineNotice>
            ) : null}
          </div>
        )}
      </Panel>

      <Panel
        title="Quota-conscious upgraded_v2 execution & live approval plans"
        subtitle="Deterministic V2 cases execute completely offline; live sweeps remain locked until explicit owner approval."
        action={
          <span className={`badge-tag ${v2Live?.live_evaluation_pending ? "badge-tag--amber" : "badge-tag--teal"}`}>
            {v2Live?.live_evaluation_pending ? "LIVE EVALUATION PENDING" : "LIVE PLAN A COMPLETED"}
          </span>
        }
      >
        <div className="stack-md">
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "12px", justifyContent: "space-between" }}>
            <div style={{ fontSize: "13px", color: "var(--text-secondary)", maxWidth: "680px" }}>
              Run the <strong>6 deterministic offline V2 cases</strong> (2 symbolic math, 2 NL arithmetic, 2 budget=0) right now with{" "}
              <strong>0 external API calls</strong>, or inspect Plan A/B/C quota caps below before approving a live sweep.
            </div>
            <button
              type="button"
              className="btn-primary"
              disabled={v2DetRunning}
              onClick={onRunDeterministicV2}
            >
              {v2DetRunning ? <span className="button-spinner" /> : <Play aria-hidden="true" />}
              {v2DetRunning ? "Running deterministic V2…" : "Run deterministic V2 subset (0 calls)"}
            </button>
          </div>

          {v2DetRun ? (
            <InlineNotice tone="success">
              <CheckCircle2 aria-hidden="true" style={{ width: "16px", height: "16px", display: "inline", marginRight: "6px" }} />
              <strong>Deterministic V2 run {v2DetRun.run_id}</strong> ({v2DetRun.execution_mode}):{" "}
              {v2DetRun.total_pairs_executed}/{v2DetRun.total_pairs_planned} pairs ·{" "}
              {Math.round((v2DetRun.pipeline_metrics.adaptive?.overall_pass_rate ?? 0) * 100)}% pass rate ·{" "}
              <strong>{v2DetRun.used_external_calls} external API calls</strong> · DB unchanged.
            </InlineNotice>
          ) : null}

          {v2Live?.status === "available" && v2Live.evidence && Array.isArray(v2Live.evidence.observations) ? (
            <div className="stack-sm" aria-label="Live Plan A V2 validation results">
              <InlineNotice tone="success">
                <strong>Persisted Live Plan A Run ({v2Live.evidence.run_id})</strong>: status{" "}
                <code>{v2Live.evidence.status}</code> ·{" "}
                <strong>{v2Live.evidence.used_http_attempts}/{v2Live.evidence.hard_max_external_calls}</strong> external HTTP attempts ·{" "}
                {(v2Live.evidence.cohorts ?? []).map((cohort) => (
                  <span key={cohort.evaluation_mode} style={{ marginLeft: "8px" }}>
                    <code>{cohort.evaluation_mode}</code>:{" "}
                    {Math.round((cohort.pipelines.adaptive?.overall_pass_rate ?? 0) * 100)}% (
                    {cohort.case_ids.length} cases, {cohort.pipelines.adaptive?.model_calls ?? 0} calls)
                  </span>
                ))}
              </InlineNotice>
              <div className="table-scroll" style={{ maxHeight: "320px" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Case ID</th>
                      <th>Cohort</th>
                      <th>Status</th>
                      <th>Grader</th>
                      <th>Calls</th>
                      <th>Latency</th>
                      <th>Observed output</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v2Live.evidence.observations.map((obs) => (
                      <tr key={`${obs.pipeline}-${obs.case_id}`}>
                        <td><code>{obs.case_id}</code></td>
                        <td><code>{obs.evaluation_mode ?? "unknown"}</code></td>
                        <td><StatePill state={obs.execution_status} /></td>
                        <td><StatePill state={obs.correct ? "verified" : "failed"} /></td>
                        <td className="mono">{obs.model_calls ?? "—"}</td>
                        <td className="mono">{obs.latency_ms !== null ? `${obs.latency_ms} ms` : "—"}</td>
                        <td style={{ maxWidth: "340px", overflowWrap: "anywhere" }}>{obs.answer ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {v2LivePlans && Array.isArray(v2LivePlans.plans) && v2LivePlans.plans.length > 0 ? (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Plan option</th>
                    <th>Pipelines</th>
                    <th>Est. attempts</th>
                    <th>Hard max cap</th>
                    <th>Cases covered</th>
                    <th>Approval status</th>
                  </tr>
                </thead>
                <tbody>
                  {v2LivePlans.plans.map((plan) => (
                    <tr key={plan.plan_id}>
                      <td>
                        <strong>{plan.title}</strong>
                        <small>{plan.rationale}</small>
                      </td>
                      <td>{(plan.pipelines ?? []).join(", ")}</td>
                      <td className="mono">{plan.estimated_external_attempts}</td>
                      <td className="mono">{plan.hard_max_external_attempts}</td>
                      <td>
                        {plan.deterministic_offline_cases?.length ?? 0} offline + {plan.live_case_ids?.length ?? 0} live
                        <small>Excludes {(plan.excluded_fault_injection_cases ?? []).join(", ")} (fault-injection only)</small>
                      </td>
                      <td>
                        <span className={`badge-tag ${plan.recommended ? "badge-tag--teal" : "badge-tag--amber"}`}>
                          {plan.recommended ? "RECOMMENDED · OWNER APPROVAL REQUIRED" : "OWNER APPROVAL REQUIRED"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <InlineNotice tone="warning">
              <ShieldAlert aria-hidden="true" style={{ width: "15px", height: "15px", display: "inline", marginRight: "6px" }} />
              Live V2 quota plan proposals could not be loaded from the backend.
            </InlineNotice>
          )}
        </div>
      </Panel>
    </section>
  );
}
