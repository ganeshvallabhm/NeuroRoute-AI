import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mockBaseFetch() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.endsWith("/api/v1/benchmarks/v2/dataset")) {
      return new Response(JSON.stringify({
        dataset_id: "neuroroute-upgraded-v2",
        version: "2.0.0",
        suite: "upgraded_v2",
        case_count: 22,
        category_counts: {
          deterministic_symbolic_math: 2,
          deterministic_nl_arithmetic: 2,
          simple_factual_qa: 2,
          document_grounded_qa: 2,
          missing_evidence_abstention: 2,
          compound_multitool_reasoning: 2,
          strict_json_output: 2,
          truncation_recovery_budget: 2,
          vision_image_analysis: 2,
          error_budget_exhaustion: 2,
          ambiguous_prompt_rejection: 2,
        },
        evaluation_mode_counts: {
          deterministic_offline: 6,
          mocked_fault_injection: 2,
          live_or_mocked: 14,
        },
        category_evaluation_modes: {},
        preserves_v1_suites: true,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/api/v1/benchmarks/v2/live-plans")) {
      return new Response(JSON.stringify({
        dataset_id: "neuroroute-upgraded-v2",
        version: "2.0.0",
        zero_live_calls_made: true,
        requires_explicit_owner_approval: true,
        exclusion_reason: "Truncation cases require fault injection.",
        plans: [
          {
            plan_id: "plan_a_minimal_smoke",
            title: "Plan A — Minimal Adaptive Smoke (<= 10 attempts)",
            recommended: true,
            hard_max_external_attempts: 10,
            estimated_external_attempts: 8,
            optimization_preference: "balanced",
            pipelines: ["adaptive"],
            deterministic_offline_cases: ["v2-sym-001"],
            live_case_ids: ["v2-fact-001"],
            excluded_fault_injection_cases: ["v2-trunc-001", "v2-trunc-002"],
            unsupported_cases: [],
            stop_on_429: true,
            cooldown_seconds: 1.5,
            rationale: "Minimal 10-attempt budget cap.",
          },
        ],
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/api/v1/benchmarks/phase11-evidence")) {
      return new Response(JSON.stringify({
        offline_arithmetic: {
          status: "available",
          evidence_type: "LIVE OFFLINE DETERMINISTIC EXECUTION",
          external_api_calls_made: 0,
          case_count: 48,
          additional_cases_offloaded_at_zero_model_calls: 27,
          baseline_v1_1_0: {
            deterministic_offload_rate: 0.1562,
            supported_arithmetic_accuracy: 0.1562,
            overall_routing_classification_accuracy: 0.4375,
            median_executed_local_latency_ms: 2.05,
          },
          upgraded_phase_11: {
            deterministic_offload_rate: 1.0,
            supported_arithmetic_accuracy: 1.0,
            overall_routing_classification_accuracy: 1.0,
            median_executed_local_latency_ms: 1.355,
          },
        },
        failure_recovery: {
          status: "available",
          evidence_type: "CONTROLLED FAULT-INJECTION EVALUATION",
          external_api_calls_made: 0,
          scenario_count: 12,
          baseline_v1_1_0: {
            recoverable_recovery_success_rate: 0.8,
            terminal_zero_escalation_halt_rate: 0.8333,
          },
          upgraded_phase_11: {
            recoverable_recovery_success_rate: 1.0,
            terminal_zero_escalation_halt_rate: 1.0,
          },
          scenario_deltas: [
            {
              scenario_id: "fr-01",
              name: "MAX_TOKENS followed by recovery",
              expected_failure_category: "truncated_response",
              baseline_status: "failed",
              upgraded_status: "completed",
              baseline_escalations: 2,
              upgraded_escalations: 1,
              upgraded_reused_tool_outputs: [],
              unique_provider_configs_upgraded: true,
              budget_compliance: true,
              incomplete_never_verified: true,
            },
          ],
        },
        feedback_optimizer: {
          status: "available",
          evidence_type: "SIMULATED IN-MEMORY SQLITE EVALUATION",
          is_simulated: true,
          external_api_calls_made: 0,
          production_db_check: {
            inference_feedback_before: 0,
            inference_feedback_after: 0,
            production_db_unchanged: true,
          },
          current_thresholds: { min_sample_threshold: 5, switch_margin: 0.08, correctness_floor: 0.55 },
          scenarios: [],
          sensitivity_sweep: [],
          threshold_assessment: "Recommended floor adjustment to 0.70–0.75 at >=20 samples.",
        },
        v2_live_evidence: {
          status: "not_run_yet",
          live_evaluation_pending: true,
          message: "No persisted live V2 benchmark run exists yet.",
          evidence: null,
        },
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/api/v1/benchmarks/datasets")) {
      return new Response(JSON.stringify([
        {
          dataset_id: "neuroroute-smoke",
          version: "1.0.0",
          suite: "smoke",
          case_count: 6,
          category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 },
        },
        {
          dataset_id: "neuroroute-full",
          version: "1.0.0",
          suite: "full",
          case_count: 20,
          category_counts: { arithmetic: 5, factual: 4, document: 4, compound: 3, json: 2, vision: 2 },
        },
      ]), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.includes("/api/v1/benchmarks/sessions?")) {
      return new Response(JSON.stringify({ sessions: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.endsWith("/api/v1/documents")) {
      return new Response(JSON.stringify({ documents: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.endsWith("/api/v1/health")) {
      return new Response(JSON.stringify({
        status: "ok",
        service: "NeuroRoute AI",
        version: "0.3.0",
        environment: "development",
        phase: "Phase 3",
        timestamp: "2026-12-02T10:00:00Z",
        configured_slots: 4,
        total_slots: 4,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/api/v1/models/status")) {
      return new Response(JSON.stringify({
        configured_count: 4,
        total_count: 4,
        slots: [],
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/api/v1/components")) {
      return new Response(JSON.stringify({ components: [], total_count: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.endsWith("/api/v1/routing/policy")) {
      return new Response(JSON.stringify({ min_sample_threshold: 5, stats: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/api/v1/telemetry/runs")) {
      return new Response(JSON.stringify({ runs: [], total_count: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.endsWith("/api/v1/telemetry/summary")) {
      return new Response(JSON.stringify({
        total_runs: 0,
        total_component_executions: 0,
        runs_by_status: {},
        total_input_tokens: 0,
        total_output_tokens: 0,
        total_thinking_tokens: 0,
        total_provider_reported_tokens: 0,
        total_actual_billed_cost_usd: null,
        total_estimated_equivalent_cost_usd: null,
        unknown_cost_execution_count: 0,
        usage_missing_count: 0,
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    throw new Error(`Unexpected URL: ${url}`);
  });
}

describe("NeuroRoute premium frontend", () => {
  it("renders the inference playground by default", async () => {
    mockBaseFetch();
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Inference Playground" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run inference" })).toBeDisabled();
  });

  it("submits a real inference request and renders the backend response", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer")) {
        return new Response(JSON.stringify({
          run_id: "run_test_123",
          request_analysis: {
            complexity_score: 0.05,
            complexity_band: "trivial_lookup",
            detected_task_types: ["arithmetic_calculation"],
            required_capabilities: ["deterministic_arithmetic"],
            estimator_type: "heuristic_rules_v1",
          },
          workflow_graph: {
            graph_id: "graph_test",
            revision: 0,
            nodes: [{
              node_id: "calc_1",
              component_id: "tool.calculator",
              dependencies: [],
              required_capabilities: ["deterministic_arithmetic"],
              status: "completed",
              latency_ms: 0.2,
              error_message: null,
            }],
            edges: [],
            rationale: "AST calculator",
          },
          graph_revisions: [],
          final_answer: "8892",
          final_answer_node_id: "calc_1",
          assurance_state: "verified",
          answer_assurance: "verified",
          partial_results: {},
          evidence_citations: [],
          verification_results: [],
          confidence: { score: 1, level: "high", is_heuristic: true, signals: [], applied_rules: [], missing_evidence: [], known_limitations: [] },
          escalation_events: [],
          execution_status: "completed",
          total_latency_ms: 1.5,
          model_calls: 0,
          prompt_tokens: null,
          completion_tokens: null,
          thinking_tokens: null,
          total_tokens: null,
          cost_status: "not_applicable",
          actual_billed_cost_usd: 0,
          estimated_equivalent_cost_usd: 0,
          cost_coverage: { value: 0, known_model_calls: 0, unknown_model_calls: 0, complete: true },
          usage_missing_count: 0,
          budget_usage: {},
          termination_reason: "Completed within initial workflow and budget.",
          termination_reason_code: "answer_accepted",
          warnings: [],
          limitations: [],
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(<App />);
    fireEvent.change(screen.getByRole("textbox", { name: "Inference query" }), { target: { value: "Calculate 247 * 36" } });
    fireEvent.click(screen.getByRole("button", { name: "Run inference" }));
    expect(await screen.findByText("8892")).toBeInTheDocument();
  });

  it("opens model registry navigation and loads real registry endpoints", async () => {
    mockBaseFetch();
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Model Registry" }));
    expect(await screen.findByRole("heading", { name: "Model Registry" })).toBeInTheDocument();
  });

  it("opens overview navigation with empty telemetry without crashing", async () => {
    mockBaseFetch();
    render(<App />);
    expect(await screen.findByText(/Live backend connected · 4\/4 slots/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Overview" }));
    expect(await screen.findByRole("heading", { name: "NeuroRoute Command" })).toBeInTheDocument();
    expect(await screen.findByText("OK")).toBeInTheDocument();
    expect(screen.getByText("No execution activity")).toBeInTheDocument();
  });

  it("reflects unreachable backend honestly in sidebar and overview", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    render(<App />);
    expect(await screen.findByText("Backend unreachable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    expect(await screen.findByText("Offline")).toBeInTheDocument();
    expect(screen.getByText(/Backend API is unreachable/)).toBeInTheDocument();
    expect(screen.getByText("Execution activity unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Live backend connected")).not.toBeInTheDocument();
  });

  it("renders unknown cost coverage honestly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer")) {
        return new Response(JSON.stringify({
          run_id: "run_unknown_cost",
          request_analysis: { complexity_score: 0.05, complexity_band: "trivial_lookup", detected_task_types: ["simple_factual_qa"], required_capabilities: ["fast_inference"], estimator_type: "heuristic_rules_v1" },
          workflow_graph: { graph_id: "g", revision: 0, nodes: [], edges: [], rationale: "test" },
          graph_revisions: [],
          final_answer: "Paris",
          final_answer_node_id: "synth_1",
          assurance_state: "unverified",
          answer_assurance: "unverified_low_risk",
          partial_results: {},
          evidence_citations: [],
          verification_results: [],
          confidence: { score: null, level: "unverified", is_heuristic: true, signals: [], applied_rules: [], missing_evidence: [], known_limitations: [] },
          escalation_events: [],
          execution_status: "completed",
          total_latency_ms: 20,
          model_calls: 1,
          prompt_tokens: null,
          completion_tokens: null,
          thinking_tokens: null,
          total_tokens: null,
          cost_status: "unknown",
          cost_coverage: { value: null, known_model_calls: 0, unknown_model_calls: 1, complete: false },
          usage_missing_count: 1,
          budget_usage: {},
          termination_reason: "Completed within initial workflow and budget.",
          termination_reason_code: "unverified_low_risk",
          warnings: [],
          limitations: [],
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(<App />);
    fireEvent.change(screen.getByRole("textbox", { name: "Inference query" }), { target: { value: "What is the capital of France?" } });
    fireEvent.click(screen.getByRole("button", { name: "Run inference" }));
    expect(await screen.findByText("Partially known")).toBeInTheDocument();
  });

  it("loads the benchmark dataset and displays a provider-free dry-run estimate", async () => {
    const fetch = mockBaseFetch();
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{
          dataset_id: "neuroroute-smoke",
          version: "1.0.0",
          suite: "smoke",
          case_count: 6,
          category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 },
        }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/dry-run")) {
        const request = JSON.parse(String(init?.body)) as { suite: string; max_model_calls: number };
        expect(request.suite).toBe("smoke");
        return new Response(JSON.stringify({
          suite: "smoke",
          dataset_id: "neuroroute-smoke",
          dataset_version: "1.0.0",
          case_count: 6,
          execution_pairs: 18,
          pipelines: [
            { pipeline: "fixed_lightweight", estimated_model_calls: 6, unsupported_cases: ["vision"], model_provider: "gemini", model_id: "test-light", model_configured: true },
            { pipeline: "fixed_advanced", estimated_model_calls: 6, unsupported_cases: ["vision"], model_provider: "gemini", model_id: "test-advanced", model_configured: true },
            { pipeline: "adaptive", estimated_model_calls: 4, unsupported_cases: [], model_provider: null, model_id: null, model_configured: null },
          ],
          estimated_model_calls: 16,
          maximum_permitted_model_calls: request.max_model_calls,
          max_execution_seconds: 900,
          max_provider_attempts_per_call: 2,
          sequential: true,
          no_provider_requests_made: true,
          estimate_methodology: "Estimated from deterministic route requirements.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));
    expect(await screen.findByRole("option", { name: /Smoke · 6 cases · v1\.0\.0/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    expect(await screen.findByText("Estimated logical calls")).toBeInTheDocument();
    expect(screen.getByText("16")).toBeInTheDocument();
    expect(screen.getByText("Maximum permitted calls")).toBeInTheDocument();
    expect(screen.getAllByText("No comparable measurements")).toHaveLength(4);
    expect(screen.queryByRole("img", { name: "Logical model calls using matched benchmark cases" })).not.toBeInTheDocument();
    expect(fetch.mock.calls.some(([input]) => String(input).endsWith("/api/v1/benchmarks/sessions"))).toBe(false);
  });

  it("requires explicit confirmation before starting a live benchmark", async () => {
    const fetch = mockBaseFetch();
    let startRequests = 0;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/dry-run")) {
        return new Response(JSON.stringify({
          suite: "smoke", dataset_id: "neuroroute-smoke", dataset_version: "1.0.0",
          case_count: 6, execution_pairs: 18,
          pipelines: [
            { pipeline: "fixed_lightweight", estimated_model_calls: 6, unsupported_cases: [], model_provider: "gemini", model_id: "light", model_configured: true },
            { pipeline: "fixed_advanced", estimated_model_calls: 6, unsupported_cases: [], model_provider: "gemini", model_id: "advanced", model_configured: true },
            { pipeline: "adaptive", estimated_model_calls: 4, unsupported_cases: [], model_provider: null, model_id: null, model_configured: null },
          ],
          estimated_model_calls: 16, maximum_permitted_model_calls: 23,
          max_execution_seconds: 900, max_provider_attempts_per_call: 2,
          sequential: true, no_provider_requests_made: true, estimate_methodology: "Planning estimate.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions") && init?.method === "POST") {
        startRequests += 1;
        return new Response(JSON.stringify({
          session_id: "session-test", dataset_id: "neuroroute-smoke", dataset_version: "1.0.0",
          suite: "smoke", status: "queued", configuration: {}, model_configuration: {},
          progress_completed: 0, progress_total: 18, current_case_id: null, current_pipeline: null,
          elapsed_execution_ms: 0, estimated_model_calls: 16, maximum_model_calls: 23,
          aggregates: {}, error_message: null, created_at: "2026-12-03T10:00:00Z",
          started_at: null, completed_at: null,
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-test")) {
        return new Response(JSON.stringify({
          session_id: "session-test", dataset_id: "neuroroute-smoke", dataset_version: "1.0.0",
          suite: "smoke", status: "completed", configuration: {}, model_configuration: {},
          progress_completed: 18, progress_total: 18, current_case_id: null, current_pipeline: null,
          elapsed_execution_ms: 1000, estimated_model_calls: 16, maximum_model_calls: 23,
          aggregates: {}, error_message: null, created_at: "2026-12-03T10:00:00Z",
          started_at: "2026-12-03T10:00:00Z", completed_at: "2026-12-03T10:00:01Z",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-test/results")) {
        return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{
          dataset_id: "neuroroute-smoke", version: "1.0.0", suite: "smoke", case_count: 6,
          category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 },
        }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ sessions: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));
    fireEvent.click(await screen.findByRole("button", { name: "Run dry run" }));
    fireEvent.click(await screen.findByRole("button", { name: "Review benchmark start" }));
    const startButton = screen.getByRole("button", { name: "Start real benchmark" });
    expect(startButton).toBeDisabled();
    expect(startRequests).toBe(0);
    fireEvent.click(screen.getByRole("checkbox", { name: /I understand this action/ }));
    expect(startButton).toBeEnabled();
    fireEvent.click(startButton);
    expect(await screen.findByText("Benchmark started. This confirmed action may send real provider requests.")).toBeInTheDocument();
    expect(startRequests).toBe(1);
  });

  it("renders persisted pipeline results honestly and links both exports", async () => {
    const fetch = mockBaseFetch();
    const session = {
      session_id: "session-results",
      dataset_id: "neuroroute-smoke",
      dataset_version: "1.0.0",
      suite: "smoke",
      status: "completed",
      configuration: {},
      model_configuration: {},
      progress_completed: 18,
      progress_total: 18,
      current_case_id: null,
      current_pipeline: null,
      elapsed_execution_ms: 4200,
      estimated_model_calls: 16,
      maximum_model_calls: 23,
      aggregates: {},
      error_message: null,
      created_at: "2026-12-03T10:00:00Z",
      started_at: "2026-12-03T10:00:00Z",
      completed_at: "2026-12-03T10:00:04Z",
    };
    const result = (pipeline: string, latency: number) => ({
      result_id: `result-${pipeline}`,
      case_id: "smoke-arithmetic",
      pipeline,
      category: "arithmetic",
      status: "completed",
      answer: "8892",
      grade: { case_id: "smoke-arithmetic", passed: true, completed: true, checks: { numeric_match: true }, failure_reason: null },
      model_provider: "gemini",
      model_id: "test-model",
      logical_model_calls: 1,
      budget_model_calls_reserved: 1,
      http_attempts: 1,
      latency_ms: latency,
      input_tokens: null,
      output_tokens: null,
      thinking_tokens: null,
      total_tokens: null,
      provider_total_tokens: null,
      escalations: 0,
      cost_status: "unknown",
      actual_billed_cost_usd: null,
      estimated_equivalent_cost_usd: null,
      error_category: null,
      error_message: null,
    });
    const results = [
      result("fixed_lightweight", 120),
      result("fixed_advanced", 180),
      result("adaptive", 90),
    ];
    fetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{
          dataset_id: "neuroroute-smoke", version: "1.0.0", suite: "smoke", case_count: 6,
          category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 },
        }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [session] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-results")) {
        return new Response(JSON.stringify(session), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-results/results")) {
        return new Response(JSON.stringify(results), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));
    expect(await screen.findByRole("option", { name: /smoke · completed/ })).toBeInTheDocument();
    expect(await screen.findAllByText("1/1 · 100%")).toHaveLength(6);
    expect(screen.getByRole("link", { name: "Export JSON" })).toHaveAttribute("href", expect.stringContaining("/export.json"));
    expect(screen.getByRole("link", { name: "Export CSV" })).toHaveAttribute("href", expect.stringContaining("/export.csv"));
    expect(screen.getAllByText(/Unavailable/).length).toBeGreaterThan(0);
    fireEvent.click((await screen.findAllByRole("button", { name: "Details" }))[0]);
    expect(await screen.findByRole("dialog", { name: "Benchmark result smoke-arithmetic" })).toBeInTheDocument();
    expect(screen.getByText(/not exposed by the benchmark API/)).toBeInTheDocument();
  });

  it("navigates remaining pages, toggles theme, opens budget controls, and supports cancel/resume", async () => {
    const fetch = mockBaseFetch();
    let sessionStatus: "running" | "cancelled" = "running";
    const makeSession = (status: "running" | "cancelled") => ({
      session_id: "session-ctrl",
      dataset_id: "neuroroute-smoke",
      dataset_version: "1.0.0",
      suite: "smoke",
      status,
      configuration: {
        suite: "smoke",
        dataset_version: "1.0.0",
        max_model_calls: 23,
        max_execution_seconds: 900,
        case_timeout_seconds: 90,
        max_provider_attempts: 2,
        pacing_seconds: 0,
        optimization_preference: "balanced",
      },
      model_configuration: {},
      progress_completed: 2,
      progress_total: 18,
      current_case_id: status === "running" ? "smoke-factual" : null,
      current_pipeline: status === "running" ? "adaptive" : null,
      elapsed_execution_ms: 1200,
      estimated_model_calls: 16,
      maximum_model_calls: 23,
      aggregates: {},
      error_message: null,
      created_at: "2026-12-03T10:00:00Z",
      started_at: "2026-12-03T10:00:00Z",
      completed_at: status === "cancelled" ? "2026-12-03T10:00:02Z" : null,
    });

    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(JSON.stringify({
          status: "ok", service: "NeuroRoute AI", version: "0.3.0", environment: "development",
          phase: "Phase 5A: Benchmark Lab and Adaptive Inference", timestamp: "2026-12-04T10:00:00Z",
          configured_slots: 4, total_slots: 4, database_ready: true, registered_components: 9,
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/telemetry/runs")) {
        return new Response(JSON.stringify({
          runs: [{
            run_id: "run_calc_001", endpoint: "/api/v1/infer", request_summary: "Calculate 247 * 36.",
            status: "completed", complexity_tier: "trivial_lookup", complexity_score: 0.05,
            total_latency_ms: 1.2, total_prompt_tokens: null, total_completion_tokens: null,
            total_thinking_tokens: null, total_tokens: null, estimated_equivalent_cost_usd: 0,
            cost_status: "not_applicable", error_category: null, error_message: null,
            created_at: "2026-12-04T10:00:00Z",
          }],
          total_count: 1,
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer/run_calc_001/workflow")) {
        return new Response(JSON.stringify({
          run_id: "run_calc_001",
          workflow_graph: {
            graph_id: "g_1", revision: 0,
            nodes: [{
              node_id: "calc_1", component_id: "tool.calculator", dependencies: [],
              required_capabilities: ["deterministic_arithmetic"], status: "completed",
              latency_ms: 0.2, error_message: null,
            }],
            edges: [], rationale: "AST calculator",
          },
          graph_revisions: [], confidence: { score: 1, level: "high", is_heuristic: true, signals: [], missing_evidence: [] },
          budget_usage: {}, termination_reason: "Completed within initial workflow and budget.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{
          dataset_id: "neuroroute-smoke", version: "1.0.0", suite: "smoke", case_count: 6,
          category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 },
        }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [makeSession(sessionStatus)] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-ctrl/cancel") && init?.method === "POST") {
        sessionStatus = "cancelled";
        return new Response(JSON.stringify(makeSession("cancelled")), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-ctrl/resume") && init?.method === "POST") {
        sessionStatus = "running";
        return new Response(JSON.stringify(makeSession("running")), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-ctrl")) {
        return new Response(JSON.stringify(makeSession(sessionStatus)), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-ctrl/results")) {
        return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    // Theme toggle
    expect(document.documentElement.classList.contains("light")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));
    expect(document.documentElement.classList.contains("light")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));
    expect(document.documentElement.classList.contains("light")).toBe(false);

    // Budget drawer controls
    fireEvent.click(screen.getByRole("button", { name: "Budget" }));
    expect(await screen.findByRole("dialog", { name: "Execution budget" })).toBeInTheDocument();
    expect(screen.getByText("Maximum model calls")).toBeInTheDocument();
    expect(screen.getByText("Maximum duration")).toBeInTheDocument();
    expect(screen.getByText("Maximum token budget")).toBeInTheDocument();
    expect(screen.getByText("Maximum escalations")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Apply limits" }));

    // Workflow Explorer, Execution History, Architecture
    fireEvent.click(screen.getByRole("button", { name: "Workflow Explorer" }));
    expect(await screen.findByRole("heading", { name: "Workflow Explorer" })).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: /run_calc_001/ })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Execution History" }));
    expect(await screen.findByRole("heading", { name: "Execution History" })).toBeInTheDocument();
    expect(await screen.findByText("/api/v1/infer")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Architecture" }));
    expect(await screen.findByRole("heading", { name: "Architecture" })).toBeInTheDocument();
    expect(screen.getByLabelText("Adaptive inference pipeline diagram")).toBeInTheDocument();

    // Benchmark Lab cancel & resume controls
    fireEvent.click(screen.getByRole("button", { name: "Benchmark Lab" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel at safe boundary" }));
    expect(await screen.findByRole("button", { name: "Resume session" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Resume session" }));
    expect(await screen.findByRole("button", { name: "Cancel at safe boundary" })).toBeInTheDocument();
  });

  it("separates unsupported vision cases and failed provider costs in Benchmark Lab", async () => {
    const fetch = mockBaseFetch();
    const session = {
      session_id: "session-outage",
      dataset_id: "neuroroute-smoke",
      dataset_version: "1.0.0",
      suite: "smoke",
      status: "completed",
      configuration: {},
      model_configuration: {},
      progress_completed: 6,
      progress_total: 6,
      current_case_id: null,
      current_pipeline: null,
      elapsed_execution_ms: 4200,
      estimated_model_calls: 16,
      maximum_model_calls: 23,
      aggregates: {},
      error_message: null,
      created_at: "2026-12-04T10:00:00Z",
      started_at: "2026-12-04T10:00:00Z",
      completed_at: "2026-12-04T10:00:04Z",
    };
    const results = [
      {
        result_id: "r1", case_id: "smoke-factual", pipeline: "fixed_lightweight", category: "factual",
        status: "failed", answer: null, grade: { case_id: "smoke-factual", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Failed" },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 2, latency_ms: 1900,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unreachable", error_message: "Network connection failed (ConnectError).",
      },
      {
        result_id: "r2", case_id: "smoke-factual", pipeline: "fixed_advanced", category: "factual",
        status: "failed", answer: null, grade: { case_id: "smoke-factual", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Failed" },
        model_provider: "gemini", model_id: "gemini-3-flash-preview", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 2, latency_ms: 1950,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unreachable", error_message: "Network connection failed (ConnectError).",
      },
      {
        result_id: "r3", case_id: "smoke-factual", pipeline: "adaptive", category: "factual",
        status: "failed", answer: null, grade: { case_id: "smoke-factual", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Failed" },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 2, latency_ms: 1920,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unreachable", error_message: "Network connection failed (ConnectError).",
      },
      {
        result_id: "r4", case_id: "smoke-vision", pipeline: "fixed_lightweight", category: "vision",
        status: "unsupported", answer: null, grade: { case_id: "smoke-vision", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Unsupported" },
        model_provider: null, model_id: null, logical_model_calls: 0, budget_model_calls_reserved: 0, http_attempts: 0, latency_ms: 0,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "not_applicable", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unsupported_modality", error_message: "Fixed text-only pipeline",
      },
      {
        result_id: "r5", case_id: "smoke-vision", pipeline: "fixed_advanced", category: "vision",
        status: "unsupported", answer: null, grade: { case_id: "smoke-vision", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Unsupported" },
        model_provider: null, model_id: null, logical_model_calls: 0, budget_model_calls_reserved: 0, http_attempts: 0, latency_ms: 0,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "not_applicable", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unsupported_modality", error_message: "Fixed text-only pipeline",
      },
      {
        result_id: "r6", case_id: "smoke-vision", pipeline: "adaptive", category: "vision",
        status: "completed", answer: "red triangle", grade: { case_id: "smoke-vision", passed: true, completed: true, checks: { accepted_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 900,
        input_tokens: 10, output_tokens: 2, thinking_tokens: null, total_tokens: 12, provider_total_tokens: 12, escalations: 0,
        cost_status: "free_tier", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
    ];
    fetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(JSON.stringify({ status: "ok", service: "NeuroRoute AI", version: "0.3.0", environment: "development", phase: "Phase 5A", timestamp: "2026-12-04T10:00:00Z", configured_slots: 4, total_slots: 4 }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{ dataset_id: "neuroroute-smoke", version: "1.0.0", suite: "smoke", case_count: 6, category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 } }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [session] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-outage")) {
        return new Response(JSON.stringify(session), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-outage/results")) {
        return new Response(JSON.stringify(results), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));
    expect(await screen.findByText(/A completed session indicates all scheduled pairs finished/)).toBeInTheDocument();
    expect(screen.getByText(/1 unsupported-modality case reported separately/)).toBeInTheDocument();
    expect(screen.getByText("Adaptive-only modality coverage")).toBeInTheDocument();
    expect(screen.getAllByText(/0% · 0\/1 calls/)).toHaveLength(3);
    expect(screen.getAllByText("not applicable (unsupported)")).toHaveLength(2);
  });

  it("displays zero-call tokens, overall modality counts, and measured latency trade-offs honestly", async () => {
    const fetch = mockBaseFetch();
    const session = {
      session_id: "session-tradeoff",
      dataset_id: "neuroroute-smoke",
      dataset_version: "1.0.0",
      suite: "smoke",
      status: "completed",
      configuration: {},
      model_configuration: {},
      progress_completed: 9,
      progress_total: 9,
      current_case_id: null,
      current_pipeline: null,
      elapsed_execution_ms: 25000,
      estimated_model_calls: 16,
      maximum_model_calls: 23,
      aggregates: {},
      error_message: null,
      created_at: "2026-12-04T11:00:00Z",
      started_at: "2026-12-04T11:00:00Z",
      completed_at: "2026-12-04T11:00:25Z",
    };
    const results = [
      {
        result_id: "t1", case_id: "smoke-arithmetic", pipeline: "fixed_lightweight", category: "arithmetic",
        status: "completed", answer: "8892", grade: { case_id: "smoke-arithmetic", passed: true, completed: true, checks: { numeric_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 1500,
        input_tokens: 20, output_tokens: 5, thinking_tokens: null, total_tokens: 25, provider_total_tokens: 25, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
      {
        result_id: "t2", case_id: "smoke-arithmetic", pipeline: "fixed_advanced", category: "arithmetic",
        status: "completed", answer: "8892", grade: { case_id: "smoke-arithmetic", passed: true, completed: true, checks: { numeric_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3-flash-preview", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 6000,
        input_tokens: 20, output_tokens: 5, thinking_tokens: 40, total_tokens: 65, provider_total_tokens: 65, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
      {
        result_id: "t3", case_id: "smoke-arithmetic", pipeline: "adaptive", category: "arithmetic",
        status: "completed", answer: "8892", grade: { case_id: "smoke-arithmetic", passed: true, completed: true, checks: { numeric_answer_matches: true }, failure_reason: null },
        model_provider: null, model_id: null, logical_model_calls: 0, budget_model_calls_reserved: 0, http_attempts: 0, latency_ms: 20,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "not_applicable", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: 0.0, error_category: null, error_message: null,
      },
      {
        result_id: "t4", case_id: "smoke-document", pipeline: "fixed_lightweight", category: "document",
        status: "completed", answer: "90 days", grade: { case_id: "smoke-document", passed: true, completed: true, checks: { accepted_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 1200,
        input_tokens: 80, output_tokens: 12, thinking_tokens: null, total_tokens: 92, provider_total_tokens: 92, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
      {
        result_id: "t5", case_id: "smoke-document", pipeline: "fixed_advanced", category: "document",
        status: "completed", answer: "90 days", grade: { case_id: "smoke-document", passed: true, completed: true, checks: { accepted_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3-flash-preview", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 7000,
        input_tokens: 80, output_tokens: 12, thinking_tokens: 90, total_tokens: 182, provider_total_tokens: 182, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
      {
        result_id: "t6", case_id: "smoke-document", pipeline: "adaptive", category: "document",
        status: "completed", answer: "90 days", grade: { case_id: "smoke-document", passed: true, completed: true, checks: { accepted_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3-flash-preview", logical_model_calls: 3, budget_model_calls_reserved: 3, http_attempts: 3, latency_ms: 18000,
        input_tokens: 200, output_tokens: 30, thinking_tokens: 150, total_tokens: 380, provider_total_tokens: 380, escalations: 1,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
      {
        result_id: "t7", case_id: "smoke-vision", pipeline: "fixed_lightweight", category: "vision",
        status: "unsupported", answer: null, grade: { case_id: "smoke-vision", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Unsupported" },
        model_provider: null, model_id: null, logical_model_calls: 0, budget_model_calls_reserved: 0, http_attempts: 0, latency_ms: 0,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "not_applicable", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unsupported_modality", error_message: "Unsupported",
      },
      {
        result_id: "t8", case_id: "smoke-vision", pipeline: "fixed_advanced", category: "vision",
        status: "unsupported", answer: null, grade: { case_id: "smoke-vision", passed: false, completed: false, checks: { execution_completed: false }, failure_reason: "Unsupported" },
        model_provider: null, model_id: null, logical_model_calls: 0, budget_model_calls_reserved: 0, http_attempts: 0, latency_ms: 0,
        input_tokens: null, output_tokens: null, thinking_tokens: null, total_tokens: null, provider_total_tokens: null, escalations: 0,
        cost_status: "not_applicable", actual_billed_cost_usd: null, estimated_equivalent_cost_usd: null, error_category: "unsupported_modality", error_message: "Unsupported",
      },
      {
        result_id: "t9", case_id: "smoke-vision", pipeline: "adaptive", category: "vision",
        status: "completed", answer: "red triangle", grade: { case_id: "smoke-vision", passed: true, completed: true, checks: { accepted_answer_matches: true }, failure_reason: null },
        model_provider: "gemini", model_id: "gemini-3.5-flash-lite", logical_model_calls: 1, budget_model_calls_reserved: 1, http_attempts: 1, latency_ms: 1900,
        input_tokens: 900, output_tokens: 6, thinking_tokens: null, total_tokens: 906, provider_total_tokens: 906, escalations: 0,
        cost_status: "unknown", actual_billed_cost_usd: 0.0, estimated_equivalent_cost_usd: null, error_category: null, error_message: null,
      },
    ];
    fetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(JSON.stringify({ status: "ok", service: "NeuroRoute AI", version: "0.3.0", environment: "development", phase: "Phase 5A", timestamp: "2026-12-04T11:00:00Z", configured_slots: 4, total_slots: 4 }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{ dataset_id: "neuroroute-smoke", version: "1.0.0", suite: "smoke", case_count: 6, category_counts: { arithmetic: 1, factual: 1, document: 1, compound: 1, json: 1, vision: 1 } }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [session] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-tradeoff")) {
        return new Response(JSON.stringify(session), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/session-tradeoff/results")) {
        return new Response(JSON.stringify(results), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));
    expect(await screen.findByText(/Measured trade-offs:/)).toBeInTheDocument();
    expect(screen.getByText(/Small-sample limitation:/)).toBeInTheDocument();
    expect(screen.getByText("0 tokens (no model call)")).toBeInTheDocument();
    expect(screen.getByText(/3\/3 correct \(100%\)/)).toBeInTheDocument();
  });

  it("opens Quick Start guide and populates safe arithmetic example without auto-calling infer", async () => {
    const fetch = mockBaseFetch();
    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "Quick start" }));
    expect(await screen.findByRole("dialog", { name: "How NeuroRoute works" })).toBeInTheDocument();
    expect(screen.getByText(/4\. Deterministic calculator vs AI models/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Load safe arithmetic example" }));
    expect(screen.queryByRole("dialog", { name: "How NeuroRoute works" })).not.toBeInTheDocument();

    const textarea = screen.getByLabelText("Inference query") as HTMLTextAreaElement;
    expect(textarea.value).toBe("Calculate 247 * 36");
    const inferCalls = fetch.mock.calls.filter(([input]) => String(input).endsWith("/api/v1/infer"));
    expect(inferCalls.length).toBe(0);
  });

  it("displays zero-model badge and uncalibrated confidence disclosure on deterministic arithmetic run", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/infer") && init?.method === "POST") {
        return new Response(JSON.stringify({
          run_id: "run_zero_001",
          final_answer: "8892",
          answer_assurance: "verified",
          confidence: { score: 1.0, level: "high", is_heuristic: true, signals: [{ name: "calc", value: 1.0, detail: "exact" }], missing_evidence: [] },
          request_analysis: {
            modality: "text",
            detected_task_types: ["arithmetic"],
            complexity_score: 0.08,
            complexity_band: "trivial_lookup",
            requires_tools: true,
            requires_retrieval: false,
            requires_vision: false,
            requires_verification: true,
            estimated_tokens: 18,
            rationale: "Deterministic arithmetic detected.",
          },
          workflow_graph: {
            graph_id: "g_calc",
            revision: 0,
            nodes: [{
              node_id: "calc_1",
              component_id: "tool.calculator",
              dependencies: [],
              required_capabilities: ["deterministic_arithmetic"],
              status: "completed",
              latency_ms: 0.4,
              error_message: null,
            }],
            edges: [],
            rationale: "Routed directly to AST calculator.",
          },
          graph_revisions: [],
          verification_results: [{ check_name: "deterministic_math_recheck", passed: true, details: "Exact AST match." }],
          escalation_events: [],
          evidence_citations: [],
          partial_results: { calc_1: { value: 8892 } },
          total_latency_ms: 1.1,
          model_calls: 0,
          prompt_tokens: null,
          completion_tokens: null,
          thinking_tokens: null,
          total_tokens: null,
          estimated_cost_usd: 0,
          cost_status: "not_applicable",
          cost_coverage: { status: "not_applicable", value: 0, complete: true },
          execution_status: "completed",
          termination_reason: "Completed cleanly with 0 external model calls.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer/run_zero_001/workflow")) {
        return new Response(JSON.stringify({
          run_id: "run_zero_001",
          workflow_graph: {
            graph_id: "g_calc",
            revision: 0,
            nodes: [{ node_id: "calc_1", component_id: "tool.calculator", dependencies: [], required_capabilities: ["deterministic_arithmetic"], status: "completed", latency_ms: 0.4, error_message: null }],
            edges: [],
            rationale: "Routed directly to AST calculator.",
          },
          graph_revisions: [],
          confidence: { score: 1.0, level: "high", is_heuristic: true, signals: [], missing_evidence: [] },
          budget_usage: {},
          termination_reason: "Completed cleanly with 0 external model calls.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /Safe Arithmetic \(247 \* 36\)/ }));
    fireEvent.click(screen.getByRole("button", { name: "Run inference" }));

    expect(await screen.findByText("8892")).toBeInTheDocument();
    expect(screen.getByText("No external model required")).toBeInTheDocument();
    expect(screen.getByText(/Explicitly uncalibrated heuristic estimate/i)).toBeInTheDocument();
    expect(screen.getByText("0 (no model call)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Inspect DAG" }));
    expect(await screen.findByRole("heading", { name: "Workflow Explorer" })).toBeInTheDocument();
  });

  it("supports Workflow Explorer revision selection and History filtering", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/telemetry/runs")) {
        return new Response(JSON.stringify({
          runs: [
            {
              run_id: "run_esc_999", endpoint: "/api/v1/infer", request_summary: "Compound multi-step doc check",
              status: "budget_exhausted", complexity_tier: "complex_reasoning", complexity_score: 0.88,
              total_latency_ms: 910, total_prompt_tokens: 120, total_completion_tokens: 40,
              total_thinking_tokens: null, total_tokens: 160, estimated_equivalent_cost_usd: null,
              cost_status: "unknown", error_category: null, error_message: null, created_at: "2026-12-06T10:00:00Z",
            },
            {
              run_id: "run_doc_002", endpoint: "/api/v1/documents", request_summary: "Uploaded policy.txt",
              status: "completed", complexity_tier: null, complexity_score: null,
              total_latency_ms: 14, total_prompt_tokens: null, total_completion_tokens: null,
              total_thinking_tokens: null, total_tokens: null, estimated_equivalent_cost_usd: 0,
              cost_status: "not_applicable", error_category: null, error_message: null, created_at: "2026-12-06T09:50:00Z",
            },
          ],
          total_count: 2,
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer/run_esc_999/workflow")) {
        return new Response(JSON.stringify({
          run_id: "run_esc_999",
          workflow_graph: {
            graph_id: "g_esc_final",
            revision: 1,
            nodes: [
              { node_id: "ret_1", component_id: "retriever.tfidf", dependencies: [], required_capabilities: ["lexical_retrieval"], status: "completed", latency_ms: 12, error_message: null },
              { node_id: "adv_1", component_id: "model.advanced", dependencies: ["ret_1"], required_capabilities: ["complex_reasoning"], status: "completed", latency_ms: 820, error_message: null },
            ],
            edges: [{ source: "ret_1", target: "adv_1", kind: "escalation" }],
            rationale: "Escalated after verifier uncertainty.",
          },
          graph_revisions: [
            {
              graph_id: "g_esc_init",
              revision: 0,
              nodes: [
                { node_id: "ret_1", component_id: "retriever.tfidf", dependencies: [], required_capabilities: ["lexical_retrieval"], status: "completed", latency_ms: 12, error_message: null },
              ],
              edges: [],
              rationale: "Initial single-branch plan.",
            },
            {
              graph_id: "g_esc_final",
              revision: 1,
              nodes: [
                { node_id: "ret_1", component_id: "retriever.tfidf", dependencies: [], required_capabilities: ["lexical_retrieval"], status: "completed", latency_ms: 12, error_message: null },
                { node_id: "adv_1", component_id: "model.advanced", dependencies: ["ret_1"], required_capabilities: ["complex_reasoning"], status: "completed", latency_ms: 820, error_message: null },
              ],
              edges: [{ source: "ret_1", target: "adv_1", kind: "escalation" }],
              rationale: "Escalated after verifier uncertainty.",
            },
          ],
          confidence: { score: 0.62, level: "medium", is_heuristic: true, signals: [], missing_evidence: [] },
          budget_usage: {},
          termination_reason: "Escalation cap reached cleanly.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Execution History" }));
    expect(await screen.findByText(/run_esc_999/)).toBeInTheDocument();
    expect(screen.getByText(/run_doc_002/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Search execution history"), { target: { value: "policy" } });
    expect(screen.queryByText(/run_esc_999/)).not.toBeInTheDocument();
    expect(screen.getByText(/run_doc_002/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Search execution history"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Inspect DAG" }));

    expect(await screen.findByRole("button", { name: "Revision 0 (1 nodes)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revision 1 (2 nodes)" })).toBeInTheDocument();
    expect(screen.getByText(/Escalated after verifier uncertainty/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Revision 0 (1 nodes)" }));
    expect(screen.getByText(/Initial single-branch plan/)).toBeInTheDocument();
  });

  it("distinguishes 4 logical slots from 2 distinct configured models in Model Registry without auto-probing", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/models/status")) {
        return new Response(JSON.stringify({
          configured_count: 4,
          total_count: 4,
          slots: [
            { slot: "lightweight", configured: true, provider: "gemini", model_id: "gemini-3.5-flash-lite", base_url: "https://generativelanguage.googleapis.com", missing_reason: null },
            { slot: "advanced", configured: true, provider: "gemini", model_id: "gemini-3-flash-preview", base_url: "https://generativelanguage.googleapis.com", missing_reason: null },
            { slot: "vision", configured: true, provider: "gemini", model_id: "gemini-3.5-flash-lite", base_url: "https://generativelanguage.googleapis.com", missing_reason: null },
            { slot: "verifier", configured: true, provider: "gemini", model_id: "gemini-3-flash-preview", base_url: "https://generativelanguage.googleapis.com", missing_reason: null },
          ],
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Model Registry" }));

    expect(await screen.findByText("Distinct configured models")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText(/both advanced and verifier slots resolve to gemini-3-flash-preview/i)).toBeInTheDocument();

    const probeCalls = fetch.mock.calls.filter(([input]) => String(input).includes("test-connectivity"));
    expect(probeCalls.length).toBe(0);
  });

  it("derives arithmetic savings dynamically on matched 5-case arithmetic evidence", async () => {
    const fetch = mockBaseFetch();
    const session = {
      session_id: "1de6d747bddd4482a362acfa71afa0dd",
      dataset_id: "neuroroute-full",
      dataset_version: "1.0.0",
      suite: "full",
      status: "quota_exhausted",
      configuration: {},
      model_configuration: {},
      progress_completed: 17,
      progress_total: 60,
      current_case_id: "full-factual-1",
      current_pipeline: "adaptive",
      elapsed_execution_ms: 158000,
      estimated_model_calls: 54,
      maximum_model_calls: 96,
      aggregates: {},
      error_message: "Gemini returned HTTP 429.",
      created_at: "2026-12-06T08:00:00Z",
      started_at: "2026-12-06T08:00:00Z",
      completed_at: null,
    };

    const makeRow = (
      idx: number,
      pipeline: "fixed_lightweight" | "fixed_advanced" | "adaptive",
      calls: number,
      tokens: number | null,
      latency: number,
    ) => ({
      result_id: `arith-${idx}-${pipeline}`,
      case_id: `arith-${idx}`,
      pipeline,
      category: "arithmetic",
      status: "completed",
      answer: "100",
      grade: { case_id: `arith-${idx}`, passed: true, completed: true, checks: { exact: true }, failure_reason: null },
      model_provider: calls > 0 ? "gemini" : null,
      model_id: calls > 0 ? (pipeline === "fixed_advanced" ? "gemini-3-flash-preview" : "gemini-3.5-flash-lite") : null,
      logical_model_calls: calls,
      budget_model_calls_reserved: calls,
      http_attempts: calls,
      latency_ms: latency,
      input_tokens: tokens,
      output_tokens: tokens !== null ? 0 : null,
      thinking_tokens: null,
      total_tokens: tokens,
      provider_total_tokens: tokens,
      escalations: 0,
      cost_status: calls === 0 ? "not_applicable" : "unknown",
      actual_billed_cost_usd: 0,
      estimated_equivalent_cost_usd: null,
      error_category: null,
      error_message: null,
    });

    const results = [
      makeRow(1, "fixed_lightweight", 1, 67, 4100),
      makeRow(1, "fixed_advanced", 1, 210, 9900),
      makeRow(1, "adaptive", 0, null, 2),
      makeRow(2, "fixed_lightweight", 1, 67, 4300),
      makeRow(2, "fixed_advanced", 1, 210, 10050),
      makeRow(2, "adaptive", 0, null, 3),
      makeRow(3, "fixed_lightweight", 1, 67, 4496.36),
      makeRow(3, "fixed_advanced", 1, 210, 10154.88),
      makeRow(3, "adaptive", 1, 26, 3310.51),
      makeRow(4, "fixed_lightweight", 1, 68, 4600),
      makeRow(4, "fixed_advanced", 1, 211, 10300),
      makeRow(4, "adaptive", 1, 27, 3400),
      makeRow(5, "fixed_lightweight", 1, 68, 4700),
      makeRow(5, "fixed_advanced", 1, 212, 10400),
      makeRow(5, "adaptive", 1, 27, 3500),
    ];

    fetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(JSON.stringify({ status: "ok", service: "NeuroRoute AI", version: "0.3.0", environment: "development", phase: "Phase 8", timestamp: "2026-12-06T08:00:00Z", configured_slots: 4, total_slots: 4 }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(JSON.stringify({ documents: [] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/datasets")) {
        return new Response(JSON.stringify([{ dataset_id: "neuroroute-full", version: "1.0.0", suite: "full", case_count: 20, category_counts: { arithmetic: 5 } }]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/api/v1/benchmarks/sessions?")) {
        return new Response(JSON.stringify({ sessions: [session] }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/1de6d747bddd4482a362acfa71afa0dd")) {
        return new Response(JSON.stringify(session), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/benchmarks/sessions/1de6d747bddd4482a362acfa71afa0dd/results")) {
        return new Response(JSON.stringify(results), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { "Content-Type": "application/json" } });
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Benchmark Lab" }));

    expect(await screen.findByText(/5 matched arithmetic cases/i)).toBeInTheDocument();
    expect(screen.getByText("40% fewer model calls vs fixed baselines")).toBeInTheDocument();
    expect(screen.getByText("76.3% fewer tokens vs lightweight")).toBeInTheDocument();
    expect(screen.getByText("92.4% fewer tokens vs advanced")).toBeInTheDocument();
    expect(screen.getByText("26.4% lower median latency vs lightweight")).toBeInTheDocument();
    expect(screen.getByText("67.4% lower median latency vs advanced")).toBeInTheDocument();
  });

  it("displays post-execution cancelled/completed node states rather than stale pre-execution pending snapshots in Workflow Explorer", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/telemetry/runs")) {
        return new Response(JSON.stringify({
          runs: [{
            run_id: "f3ed73bb00c24a028caef7a887886b34",
            endpoint: "/api/v1/infer",
            request_summary: "Explain cloud computing with three examples.",
            status: "budget_exhausted",
            complexity_tier: "trivial_lookup",
            complexity_score: 0.05,
            total_latency_ms: 5.1,
            total_prompt_tokens: null,
            total_completion_tokens: null,
            total_thinking_tokens: null,
            total_tokens: null,
            estimated_equivalent_cost_usd: null,
            cost_status: "not_applicable",
            error_category: "model_call_budget",
            error_message: "Terminated cleanly due to computational budget limit.",
            created_at: "2026-12-06T12:49:20Z",
          }],
          total_count: 1,
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.endsWith("/api/v1/infer/f3ed73bb00c24a028caef7a887886b34/workflow")) {
        return new Response(JSON.stringify({
          run_id: "f3ed73bb00c24a028caef7a887886b34",
          workflow_graph: {
            graph_id: "8853072702a4",
            revision: 0,
            nodes: [{
              node_id: "synth_1",
              component_id: "model.lightweight",
              dependencies: [],
              required_capabilities: ["text_generation"],
              status: "cancelled",
              latency_ms: null,
              error_message: "Model call budget (0) exhausted.",
            }],
            edges: [],
            rationale: "Conservative default.",
          },
          graph_revisions: [{
            graph_id: "8853072702a4",
            revision: 0,
            nodes: [{
              node_id: "synth_1",
              component_id: "model.lightweight",
              dependencies: [],
              required_capabilities: ["text_generation"],
              status: "pending",
              latency_ms: null,
              error_message: null,
            }],
            edges: [],
            rationale: "Conservative default.",
          }],
          confidence: { score: null, level: "unverified", is_heuristic: true, signals: [], missing_evidence: [] },
          budget_usage: {},
          termination_reason: "Terminated cleanly due to computational budget limit.",
          decision_summary: {
            detected_task_types: ["general_lookup"],
            complexity_band: "trivial_lookup",
            complexity_score: 0.05,
            complexity_signals: ["Short query (6 words)."],
            selected_components: ["model.lightweight"],
            routing_rationale: "Conservative default.",
            budget_allocation: "synth_1(model.lightweight): max_tokens=160, effort=minimal",
            avoided_calls_reason: "Avoided redundant verifier.",
            verification_outcome: "No explicit verification checks executed.",
            escalation_trigger: "None",
            strategy_changes: [],
            final_stopping_reason: "budget_exhausted",
            is_legacy_partial: false,
          },
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Workflow Explorer" }));
    expect(await screen.findByText(/f3ed73bb00c2/)).toBeInTheDocument();
    expect(await screen.findByText("cancelled")).toBeInTheDocument();
    expect(screen.queryByText("pending")).not.toBeInTheDocument();
    expect(screen.getByText(/Avoided redundant verifier\./i)).toBeInTheDocument();
  });

  it("runs isolated 6-step routing intelligence simulation on Model Registry page", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/routing/simulate-evaluation")) {
        return new Response(
          JSON.stringify({
            is_simulated: true,
            environment: "isolated_in_memory_sqlite",
            production_db_mutated: false,
            model_api_calls_made: 0,
            methodology_note: "Controlled 6-step simulated feedback lifecycle in isolated SQLite.",
            min_sample_threshold: 5,
            switch_margin_threshold: 0.08,
            correctness_floor: 0.55,
            before_selected_component: "model.lightweight",
            after_selected_component: "model.advanced",
            before_correctness_rate: 0.0,
            after_correctness_rate: 0.8571,
            steps: [
              {
                step: 1,
                title: "Initial conservative default",
                capability_key: "standard_reasoning",
                selected_component: "model.lightweight",
                expected_component: "model.lightweight",
                passed: true,
                details: "0 samples retained default.",
              },
              {
                step: 3,
                title: "Threshold & margin triggered adaptation",
                capability_key: "standard_reasoning",
                selected_component: "model.advanced",
                expected_component: "model.advanced",
                passed: true,
                details: "Switched after 12 labeled samples.",
              },
            ],
            policy_audit_history: [],
            final_stats: [],
            limitations: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Model Registry" }));
    const simButton = await screen.findByRole("button", { name: /Run 6-Step Evaluation/i });
    fireEvent.click(simButton);

    expect(await screen.findByText(/SIMULATED TEMP DB \(0 API calls\)/i)).toBeInTheDocument();
    expect(screen.getByText("Threshold & margin triggered adaptation")).toBeInTheDocument();
  });

  it("displays 7-scenario guided judge walkthrough in QuickStartModal without auto-calling providers", async () => {
    const fetch = mockBaseFetch();
    render(<App />);

    fireEvent.click(screen.getAllByRole("button", { name: /^Quick start$/i })[0]);
    expect(await screen.findByText(/7-SCENARIO GUIDED JUDGE WALKTHROUGH/i)).toBeInTheDocument();
    expect(screen.getByText(/Natural-language arithmetic offload/i)).toBeInTheDocument();
    expect(screen.getByText(/SIMULATED TEMP DB \(0 API calls\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/HISTORICAL/i).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /Load NL arithmetic/i }));
    expect(await screen.findByDisplayValue("What is 15 percent of 2400?")).toBeInTheDocument();
    expect(
      fetch.mock.calls.some(([url]) => String(url).includes("/api/v1/infer") || String(url).includes("test-connectivity")),
    ).toBe(false);
  });

  it("displays Phase 11 evidence charts, V2 dry-run selector, and runs 0-call deterministic V2 subset cleanly", async () => {
    const fetch = mockBaseFetch();
    const baseImpl = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/benchmarks/v2/dry-run")) {
        return new Response(
          JSON.stringify({
            dataset_id: "neuroroute-upgraded-v2",
            version: "2.0.0",
            suite: "upgraded_v2",
            case_count: 22,
            execution_pairs: 66,
            optimization_preference: "balanced",
            estimated_total_model_calls: 49,
            estimated_adaptive_calls_saved_vs_fixed_advanced: 1,
            estimated_text_subset_calls_saved_vs_fixed_advanced: 3,
            pipelines: [
              {
                pipeline: "fixed_advanced",
                estimated_model_calls: 18,
                deterministic_zero_call_cases: 2,
                unsupported_cases: ["v2-vis-001", "v2-vis-002"],
                model_provider: "gemini",
                model_id: "gemini-3-flash-preview",
                model_configured: true,
              },
              {
                pipeline: "adaptive",
                estimated_model_calls: 15,
                deterministic_zero_call_cases: 6,
                unsupported_cases: [],
                model_provider: null,
                model_id: null,
                model_configured: null,
              },
            ],
            no_provider_requests_made: true,
            methodology_note: "Zero external requests during dry-run.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/benchmarks/v2/run")) {
        return new Response(
          JSON.stringify({
            run_id: "v2run-det001",
            created_at: "2026-12-06T22:00:00Z",
            dataset_id: "neuroroute-upgraded-v2",
            version: "2.0.0",
            execution_mode: "deterministic_only",
            plan_id: "deterministic_subset",
            status: "completed",
            halted_reason: null,
            optimization_preference: "balanced",
            hard_max_external_calls: 0,
            used_external_calls: 0,
            used_http_attempts: 0,
            elapsed_seconds: 0.02,
            total_pairs_planned: 6,
            total_pairs_executed: 6,
            production_db_mutated: false,
            historical_v1_sessions_preserved: true,
            cohorts: [],
            pipeline_metrics: {
              adaptive: {
                pipeline: "adaptive",
                case_count: 6,
                overall_pass_rate: 1.0,
                category_accuracy: {},
                model_calls: 0,
                model_calls_saved_vs_advanced: null,
                deterministic_offload_rate: 1.0,
                false_offload_rate: 0.0,
                false_negative_offload_rate: 0.0,
                truncation_occurrence_rate: 0.0,
                truncation_recovery_success_rate: null,
                mean_latency_ms: 1.2,
                median_latency_ms: 1.1,
                p95_latency_ms: 1.5,
                total_tokens: 0,
                cost_coverage: null,
                unsupported_count: 0,
                outage_count: 0,
                evaluation_mode_breakdown: {},
              },
            },
            observations: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return baseImpl(input, init);
    });

    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Benchmark Lab" }));

    expect(await screen.findByText(/LIVE OFFLINE · 0 API CALLS/i)).toBeInTheDocument();
    expect(screen.getAllByText(/MOCKED FAULT-INJECTION/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/100% isolated/i)).toBeInTheDocument();
    expect(screen.getByText(/Plan A — Minimal Adaptive Smoke/i)).toBeInTheDocument();

    const datasetSelect = screen.getByLabelText("Evaluation dataset");
    fireEvent.change(datasetSelect, { target: { value: "upgraded_v2" } });
    fireEvent.click(screen.getByRole("button", { name: /Run dry run/i }));
    expect(await screen.findByText(/Estimated total V2 calls/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run deterministic V2 subset/i }));
    expect(await screen.findByText(/Deterministic V2 run v2run-det001/i)).toBeInTheDocument();
    expect(screen.getAllByText(/0 external API calls/i).length).toBeGreaterThanOrEqual(2);
  });
});
