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
  cost_coverage: {
    value: number | null;
    known_model_calls: number;
    unknown_model_calls: number;
    complete: boolean;
  };
  usage_missing_count: number;
  warnings: string[];
}

export interface DocumentSummaryDTO {
  document_id: string;
  filename: string;
  chunk_count: number;
  page_count: number;
}

export function runAdaptiveInference(payload: InferRequestPayload): Promise<InferResponseDTO> {
  return requestJson<InferResponseDTO>("/api/v1/infer", {
    method: "POST",
    body: JSON.stringify(payload),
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
