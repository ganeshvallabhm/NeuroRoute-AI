import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("NeuroRoute AI Phase 0 Console", () => {
  it("loads backend health and configured model slots", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            service: "NeuroRoute AI",
            version: "0.1.0",
            environment: "development",
            phase: "Phase 0: Foundation & Connectivity",
            timestamp: "2026-12-02T05:30:00Z",
            configured_slots: 1,
            total_slots: 4,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/models/status")) {
        return new Response(
          JSON.stringify({
            configured_count: 1,
            total_count: 4,
            slots: [
              {
                slot: "lightweight",
                provider: "openai_compatible",
                model_id: "llama-3.1-8b-instant",
                base_url: "https://api.groq.com/openai/v1",
                has_api_key: true,
                configured: true,
                missing_reason: null,
              },
              {
                slot: "verifier",
                provider: "gemini",
                model_id: "gemini-2.5-flash",
                base_url: "https://generativelanguage.googleapis.com/v1beta",
                has_api_key: false,
                configured: false,
                missing_reason: "Missing GEMINI_API_KEY for Gemini provider.",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(
          JSON.stringify({ documents: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/models/test-connectivity")) {
        return new Response(
          JSON.stringify({
            connected_count: 1,
            checked_at: "2026-12-02T05:30:05Z",
            results: [
              {
                slot: "lightweight",
                provider: "openai_compatible",
                model_id: "llama-3.1-8b-instant",
                base_url: "https://api.groq.com/openai/v1",
                configured: true,
                reachable: true,
                status: "connected",
                latency_ms: 142.5,
                response_preview: "OK",
                usage: null,
                error: null,
                checked_at: "2026-12-02T05:30:05Z",
              },
              {
                slot: "verifier",
                provider: "gemini",
                model_id: "gemini-2.5-flash",
                base_url: "https://generativelanguage.googleapis.com/v1beta",
                configured: false,
                reachable: false,
                status: "unconfigured",
                latency_ms: null,
                response_preview: null,
                usage: null,
                error: "Missing GEMINI_API_KEY for Gemini provider.",
                checked_at: "2026-12-02T05:30:05Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(<App />);

    expect(await screen.findByText("OK")).toBeInTheDocument();
    expect(screen.getByText("1 / 4")).toBeInTheDocument();
    expect(screen.getByText("llama-3.1-8b-instant")).toBeInTheDocument();
    expect(screen.getByText("Missing GEMINI_API_KEY for Gemini provider.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Test All Connections" }));

    await waitFor(() => {
      expect(screen.getByText(/142\.5 ms/)).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it("shows honest unreachable error when backend fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<App />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Backend unreachable: Connection refused");
  });

  it("executes adaptive inference in the Phase 2 playground", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            service: "NeuroRoute AI",
            version: "0.3.0",
            environment: "development",
            phase: "Phase 2",
            timestamp: "2026-12-02T10:00:00Z",
            configured_slots: 4,
            total_slots: 4,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/models/status")) {
        return new Response(
          JSON.stringify({ configured_count: 4, total_count: 4, slots: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/documents")) {
        return new Response(
          JSON.stringify({ documents: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/infer")) {
        return new Response(
          JSON.stringify({
            run_id: "run_test_123",
            request_analysis: {
              complexity_score: 0.21,
              complexity_band: "focused_single_tool",
              detected_task_types: ["arithmetic_calculation"],
              required_capabilities: ["deterministic_arithmetic"],
              estimator_type: "heuristic_rules_v1",
            },
            workflow_graph: {
              graph_id: "g1",
              revision: 0,
              nodes: [
                {
                  node_id: "calc_1",
                  component_id: "tool.calculator",
                  dependencies: [],
                  required_capabilities: ["deterministic_arithmetic"],
                  status: "completed",
                  latency_ms: 0.2,
                  error_message: null,
                },
              ],
              edges: [],
              rationale: "Direct AST calculator",
            },
            final_answer: "8892",
            evidence_citations: [],
            verification_results: [],
            confidence: {
              score: 0.9,
              level: "high",
              is_heuristic: true,
              signals: [],
              missing_evidence: [],
            },
            escalation_events: [],
            execution_status: "completed",
            total_latency_ms: 1.5,
            model_calls: 0,
            prompt_tokens: null,
            completion_tokens: null,
            thinking_tokens: null,
            total_tokens: null,
            cost_status: "not_applicable",
            termination_reason: "Completed within initial workflow and budget.",
            warnings: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "Math (No LLM)" }));
    fireEvent.click(screen.getByRole("button", { name: "Execute Inference" }));

    expect(await screen.findByText("8892")).toBeInTheDocument();
    expect(screen.getByText(/run_id: run_test_123/)).toBeInTheDocument();
  });
});
