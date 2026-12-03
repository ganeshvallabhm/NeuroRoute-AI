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
        cost_coverage: { value: null, known_model_calls: 0, unknown_model_calls: 0, complete: true },
        components: [],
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
    fireEvent.click(await screen.findByRole("button", { name: "Overview" }));
    expect(await screen.findByRole("heading", { name: "NeuroRoute Command" })).toBeInTheDocument();
    expect(screen.getByText("No execution activity")).toBeInTheDocument();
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
});
