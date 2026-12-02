export type ModelSlotName = "lightweight" | "advanced" | "vision" | "verifier";
export type ProviderKind = "openai_compatible" | "gemini" | "ollama";
export type ConnectivityStatus = "connected" | "unconfigured" | "unreachable" | "error";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  phase: string;
  timestamp: string;
  configured_slots: number;
  total_slots: number;
}

export interface SlotStatus {
  slot: ModelSlotName;
  provider: ProviderKind;
  model_id: string;
  base_url: string;
  has_api_key: boolean;
  configured: boolean;
  missing_reason: string | null;
}

export interface ModelsStatusResponse {
  slots: SlotStatus[];
  configured_count: number;
  total_count: number;
}

export interface TokenUsage {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  estimated_cost_usd: number | null;
}

export interface ConnectivityResult {
  slot: ModelSlotName;
  provider: ProviderKind;
  model_id: string;
  base_url: string;
  configured: boolean;
  reachable: boolean;
  status: ConnectivityStatus;
  latency_ms: number | null;
  response_preview: string | null;
  usage: TokenUsage | null;
  error: string | null;
  checked_at: string;
}

export interface ConnectivityTestResponse {
  results: ConnectivityResult[];
  connected_count: number;
  checked_at: string;
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  return (configured ? configured : "http://127.0.0.1:8000").replace(/\/+$/, "");
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const response = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text || response.statusText}`);
  }
  return (await response.json()) as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/v1/health", { method: "GET", signal });
}

export function fetchModelsStatus(signal?: AbortSignal): Promise<ModelsStatusResponse> {
  return requestJson<ModelsStatusResponse>("/api/v1/models/status", { method: "GET", signal });
}

export function testModelConnectivity(
  slot?: ModelSlotName,
  prompt = "Reply with OK.",
): Promise<ConnectivityTestResponse> {
  return requestJson<ConnectivityTestResponse>("/api/v1/models/test-connectivity", {
    method: "POST",
    body: JSON.stringify({ slot: slot ?? null, prompt }),
  });
}
