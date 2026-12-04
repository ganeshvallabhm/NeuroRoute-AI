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
});
