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

export function isRequestAbortError(error: unknown): boolean {
  return error instanceof DOMException
    ? error.name === "AbortError"
    : error instanceof Error && error.name === "AbortError";
}

export class RequestTimeoutError extends Error {
  constructor() {
    super("Request timed out.");
    this.name = "RequestTimeoutError";
  }
}

export function isRequestTimeoutError(error: unknown): error is RequestTimeoutError {
  return error instanceof RequestTimeoutError;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  const controller = new AbortController();
  const parentSignal = init?.signal;
  const abortFromParent = () => controller.abort();
  let timedOut = false;
  if (parentSignal?.aborted) controller.abort();
  else parentSignal?.addEventListener("abort", abortFromParent, { once: true });
  const timeout = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 60_000);
  try {
    const response = await fetch(url, {
      ...init,
      signal: controller.signal,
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
  } catch (error) {
    if (timedOut) throw new RequestTimeoutError();
    throw error;
  } finally {
    window.clearTimeout(timeout);
    parentSignal?.removeEventListener("abort", abortFromParent);
  }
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
  signal?: AbortSignal,
): Promise<ConnectivityTestResponse> {
  return requestJson<ConnectivityTestResponse>("/api/v1/models/test-connectivity", {
    method: "POST",
    body: JSON.stringify({ slot: slot ?? null, prompt }),
    signal,
  });
}

export type OptimizationPreference = "speed" | "balanced" | "cost_efficiency" | "reliability";

export interface InferRequestPayload {
  query: string;
  document_ids?: string[] | null;
  image_base64?: string | null;
  image_content_type?: string | null;
  optimization_preference?: OptimizationPreference;
  max_model_calls?: number;
  max_execution_seconds?: number;
  max_token_budget?: number;
  max_escalations?: number;
}

export interface WorkflowNodeDTO {
  node_id: string;
  component_id: string;
  dependencies: string[];
  required_capabilities: string[];
  status: string;
  latency_ms: number | null;
  error_message: string | null;
}

export interface WorkflowEdgeDTO {
  source: string;
  target: string;
  binding: string | null;
}

export interface WorkflowGraphDTO {
  graph_id: string;
  revision: number;
  nodes: WorkflowNodeDTO[];
  edges: WorkflowEdgeDTO[];
  rationale: string;
}

export interface VerificationCheckDTO {
  check_name: string;
  check_type: string;
  passed: boolean | null;
  details: string;
}

export interface ConfidenceSignalDTO {
  signal: string;
  value: number | null;
  weight: number;
  explanation: string;
}

export interface ConfidenceReportDTO {
  score: number | null;
  level: string;
  is_heuristic: boolean;
  signals: ConfidenceSignalDTO[];
  missing_evidence: string[];
}

export interface EscalationEventDTO {
  attempt: number;
  trigger_reason: string;
  action_taken: string;
  added_node_ids: string[];
  succeeded: boolean;
}

export interface EvidenceCitationDTO {
  document_id: string;
  chunk_id: string;
  source_filename: string;
  page_number: number | null;
  relevance_score: number;
  excerpt: string;
}

export interface InferResponseDTO {
  run_id: string;
  request_analysis: {
    complexity_score: number;
    complexity_band: string;
    detected_task_types: string[];
    required_capabilities: string[];
    estimator_type: string;
  };
  workflow_graph: WorkflowGraphDTO;
  final_answer: string | null;
  final_answer_node_id: string | null;
  assurance_state: "verified" | "unverified" | "insufficient_evidence" | "failed" | "unknown";
  answer_assurance: "verified" | "unverified_low_risk" | "verification_failed" | "abstained";
  partial_results: Record<string, unknown>;
  evidence_citations: EvidenceCitationDTO[];
  verification_results: VerificationCheckDTO[];
  confidence: ConfidenceReportDTO;
  escalation_events: EscalationEventDTO[];
  execution_status: string;
  total_latency_ms: number;
  model_calls: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  thinking_tokens: number | null;
  total_tokens: number | null;
  cost_status: string;
  termination_reason: string;
  termination_reason_code: string;
  cost_coverage?: {
    value: number | null;
    known_model_calls: number;
    unknown_model_calls: number;
    complete: boolean;
  } | null;
  usage_missing_count: number;
  warnings: string[];
}

export interface DocumentSummaryDTO {
  document_id: string;
  filename: string;
  chunk_count: number;
  page_count: number;
}

export function runAdaptiveInference(payload: InferRequestPayload, signal?: AbortSignal): Promise<InferResponseDTO> {
  return requestJson<InferResponseDTO>("/api/v1/infer", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchDocuments(signal?: AbortSignal): Promise<{ documents: DocumentSummaryDTO[] }> {
  return requestJson<{ documents: DocumentSummaryDTO[] }>("/api/v1/documents", {
    method: "GET",
    signal,
  });
}

export async function uploadDocumentFile(file: File): Promise<{ document_id: string; filename: string }> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch(`${getApiBaseUrl()}/api/v1/documents/upload`, {
    method: "POST",
    body: form,
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text || response.statusText}`);
  }
  return (await response.json()) as { document_id: string; filename: string };
}

export function submitRunFeedback(runId: string, isCorrect: boolean): Promise<{ feedback_id: string }> {
  return requestJson<{ feedback_id: string }>("/api/v1/feedback", {
    method: "POST",
    body: JSON.stringify({ run_id: runId, is_correct: isCorrect }),
  });
}

export interface ComponentDTO {
  component_id: string;
  category: string;
  name: string;
  description: string;
  capabilities: string[];
  timeout_seconds: number;
  allowlisted: boolean;
  uses_llm: boolean;
}

export interface ComponentsResponse {
  components: ComponentDTO[];
  total_count: number;
}

export interface TelemetryRunDTO {
  run_id: string;
  endpoint: string;
  request_summary: string;
  status: string;
  complexity_tier: string | null;
  complexity_score: number | null;
  total_latency_ms: number | null;
  total_prompt_tokens: number | null;
  total_completion_tokens: number | null;
  total_thinking_tokens: number | null;
  total_tokens: number | null;
  estimated_equivalent_cost_usd: number | null;
  cost_status: string;
  error_category: string | null;
  error_message: string | null;
  created_at: string;
}

export interface TelemetryRunsResponse {
  runs: TelemetryRunDTO[];
  total_count: number;
}

export interface TelemetrySummaryResponse {
  total_runs: number;
  total_component_executions: number;
  runs_by_status: Record<string, number>;
  total_input_tokens: number;
  total_output_tokens: number;
  total_thinking_tokens: number;
  total_provider_reported_tokens: number;
  total_actual_billed_cost_usd: number | null;
  total_estimated_equivalent_cost_usd: number | null;
  unknown_cost_execution_count: number;
  usage_missing_count: number;
  cost_coverage: {
    value: number | null;
    known_model_calls: number;
    unknown_model_calls: number;
    complete: boolean;
  };
  components: Array<{
    component_id: string;
    component_category: string;
    execution_count: number;
    success_count: number;
    error_count: number;
    avg_latency_ms: number;
  }>;
}

export interface RoutingPolicyStatDTO {
  capability_key: string;
  component_id: string;
  sample_count: number;
  verified_correct_count: number;
  failure_count: number;
  escalation_count: number;
  avg_latency_ms: number;
  avg_tokens: number;
  correctness_rate: number | null;
  eligible_for_routing: boolean;
}

export interface RoutingPolicyResponse {
  min_sample_threshold: number;
  stats: RoutingPolicyStatDTO[];
}

export function fetchComponents(signal?: AbortSignal): Promise<ComponentsResponse> {
  return requestJson<ComponentsResponse>("/api/v1/components", { method: "GET", signal });
}

export function fetchTelemetryRuns(limit = 50, signal?: AbortSignal): Promise<TelemetryRunsResponse> {
  return requestJson<TelemetryRunsResponse>(`/api/v1/telemetry/runs?limit=${limit}`, {
    method: "GET",
    signal,
  });
}

export function fetchTelemetrySummary(signal?: AbortSignal): Promise<TelemetrySummaryResponse> {
  return requestJson<TelemetrySummaryResponse>("/api/v1/telemetry/summary", {
    method: "GET",
    signal,
  });
}

export function fetchRoutingPolicy(signal?: AbortSignal): Promise<RoutingPolicyResponse> {
  return requestJson<RoutingPolicyResponse>("/api/v1/routing/policy", {
    method: "GET",
    signal,
  });
}

export function fetchRunWorkflow(runId: string, signal?: AbortSignal): Promise<{
  run_id: string;
  workflow_graph: WorkflowGraphDTO;
  graph_revisions: WorkflowGraphDTO[];
  confidence: ConfidenceReportDTO;
  budget_usage: unknown;
  termination_reason: string;
}> {
  return requestJson(`/api/v1/infer/${encodeURIComponent(runId)}/workflow`, {
    method: "GET",
    signal,
  });
}
