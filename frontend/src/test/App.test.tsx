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
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("shows honest unreachable error when backend fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Connection refused"));

    render(<App />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Backend unreachable: Connection refused");
  });
});
