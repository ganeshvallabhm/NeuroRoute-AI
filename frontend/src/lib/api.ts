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
  database_ready?: boolean;
  registered_components?: number;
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
  if (error instanceof DOMException) return error.name === "AbortError";
  if (error instanceof Error) return error.name === "AbortError";
  return typeof error === "object" && error !== null && "name" in error
    && (error as { name?: unknown }).name === "AbortError";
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

export interface StrategyTransitionDTO {
  attempt: number;
  previous_strategy: string;
  failure_reason: string;
  failure_category: string | null;
  new_strategy: string;
  escalation_reason: string;
  reused_node_ids: string[];
  remaining_budget: Record<string, unknown>;
  outcome: "succeeded" | "failed" | "partial" | "halted";
}

export interface RoutingDecisionSummaryDTO {
  detected_task_types: string[];
  complexity_band: string;
  complexity_score: number | null;
  complexity_signals: string[];
  selected_components: string[];
  routing_rationale: string;
  budget_allocation: string;
  avoided_calls_reason: string;
  verification_outcome: string;
  escalation_trigger: string;
  strategy_changes: string[];
  final_stopping_reason: string;
  is_legacy_partial?: boolean;
}

export interface EscalationEventDTO {
  attempt: number;
  trigger_reason: string;
  action_taken: string;
  added_node_ids: string[];
  succeeded: boolean;
  failure_category?: string | null;
  previous_strategy?: string | null;
  new_strategy?: string | null;
  reused_node_ids?: string[];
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
  strategy_transitions?: StrategyTransitionDTO[];
  routing_decision_summary?: RoutingDecisionSummaryDTO | null;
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

export interface PolicyAuditEntryDTO {
  capability_key: string;
  preference: string;
  previous_component: string;
  selected_component: string;
  score_margin: number | null;
  reason: string;
  recorded_at: string;
}

export interface OptimizerEvaluationStepDTO {
  step: number;
  title: string;
  capability_key: string;
  selected_component: string;
  expected_component: string;
  passed: boolean;
  details: string;
  correctness_rate_before: number | null;
  correctness_rate_after: number | null;
}

export interface OptimizerEvaluationResponse {
  is_simulated: boolean;
  environment: string;
  production_db_mutated: boolean;
  model_api_calls_made: number;
  methodology_note: string;
  min_sample_threshold: number;
  switch_margin_threshold: number;
  correctness_floor: number;
  before_selected_component: string;
  after_selected_component: string;
  before_correctness_rate: number;
  after_correctness_rate: number;
  steps: OptimizerEvaluationStepDTO[];
  policy_audit_history: PolicyAuditEntryDTO[];
  final_stats: RoutingPolicyStatDTO[];
  limitations: string[];
}

export interface RoutingPolicyResponse {
  min_sample_threshold: number;
  switch_margin_threshold?: number;
  correctness_floor?: number;
  stats: RoutingPolicyStatDTO[];
  audit_history?: PolicyAuditEntryDTO[];
}

export function fetchComponents(signal?: AbortSignal): Promise<ComponentsResponse> {
  return requestJson<ComponentsResponse>("/api/v1/components", { method: "GET", signal });
}

export function simulateOptimizerEvaluation(
  signal?: AbortSignal,
): Promise<OptimizerEvaluationResponse> {
  return requestJson<OptimizerEvaluationResponse>("/api/v1/routing/simulate-evaluation", {
    method: "POST",
    signal,
  });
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
  decision_summary?: RoutingDecisionSummaryDTO | null;
}> {
  return requestJson(`/api/v1/infer/${encodeURIComponent(runId)}/workflow`, {
    method: "GET",
    signal,
  });
}

export type BenchmarkSuite = "smoke" | "full";
export type BenchmarkPipeline = "fixed_lightweight" | "fixed_advanced" | "adaptive";
export type BenchmarkSessionStatus =
  | "queued"
  | "running"
  | "completed"
  | "cancelled"
  | "failed"
  | "resource_limit"
  | "quota_exhausted";

export interface BenchmarkDatasetDTO {
  dataset_id: string;
  version: string;
  suite: BenchmarkSuite;
  case_count: number;
  category_counts: Record<string, number>;
}

export interface BenchmarkConfigurationDTO {
  suite: BenchmarkSuite;
  dataset_version: string;
  max_model_calls: number;
  max_execution_seconds: number;
  case_timeout_seconds: number;
  max_provider_attempts: number;
  pacing_seconds: number;
  optimization_preference: OptimizationPreference;
}

export interface BenchmarkPipelineEstimateDTO {
  pipeline: BenchmarkPipeline;
  estimated_model_calls: number;
  unsupported_cases: string[];
  model_provider: string | null;
  model_id: string | null;
  model_configured: boolean | null;
}

export interface BenchmarkDryRunDTO {
  suite: BenchmarkSuite;
  dataset_id: string;
  dataset_version: string;
  case_count: number;
  execution_pairs: number;
  pipelines: BenchmarkPipelineEstimateDTO[];
  estimated_model_calls: number;
  maximum_permitted_model_calls: number;
  max_execution_seconds: number;
  max_provider_attempts_per_call: number;
  sequential: boolean;
  no_provider_requests_made: boolean;
  estimate_methodology: string;
}

export interface BenchmarkGradeDTO {
  case_id: string;
  passed: boolean;
  completed: boolean;
  checks: Record<string, boolean>;
  failure_reason: string | null;
}

export interface BenchmarkResultDTO {
  result_id: string;
  case_id: string;
  pipeline: BenchmarkPipeline;
  category: string;
  status: string;
  answer: string | null;
  grade: BenchmarkGradeDTO;
  model_provider: string | null;
  model_id: string | null;
  logical_model_calls: number | null;
  budget_model_calls_reserved: number;
  http_attempts: number | null;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  thinking_tokens: number | null;
  total_tokens: number | null;
  provider_total_tokens: number | null;
  escalations: number | null;
  cost_status: string;
  actual_billed_cost_usd: number | null;
  estimated_equivalent_cost_usd: number | null;
  error_category: string | null;
  error_message: string | null;
}

export interface BenchmarkMetricsDTO {
  case_count: number;
  accuracy: number;
  completion_rate: number;
  median_latency_ms: number | null;
  p95_latency_ms: number | null;
  latency_observations: number;
  model_calls: number | null;
  model_calls_reported_cases: number;
  total_tokens: number | null;
  token_counts_reported_cases: number;
  cost_coverage: number | null;
  priced_model_calls: number;
  unknown_cost_model_calls: number | null;
}

export interface BenchmarkSessionDTO {
  session_id: string;
  dataset_id: string;
  dataset_version: string;
  suite: BenchmarkSuite;
  status: BenchmarkSessionStatus;
  configuration: Record<string, unknown>;
  model_configuration: Record<string, unknown>;
  progress_completed: number;
  progress_total: number;
  current_case_id: string | null;
  current_pipeline: BenchmarkPipeline | null;
  elapsed_execution_ms: number;
  estimated_model_calls: number;
  maximum_model_calls: number;
  aggregates: Partial<Record<BenchmarkPipeline, BenchmarkMetricsDTO>>;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface BenchmarkSessionListDTO {
  sessions: BenchmarkSessionDTO[];
}

export interface BenchmarkResumePayload {
  max_model_calls?: number;
  max_execution_seconds?: number;
}

export function fetchBenchmarkDatasets(signal?: AbortSignal): Promise<BenchmarkDatasetDTO[]> {
  return requestJson("/api/v1/benchmarks/datasets", { method: "GET", signal });
}

export function dryRunBenchmark(
  payload: BenchmarkConfigurationDTO,
  signal?: AbortSignal,
): Promise<BenchmarkDryRunDTO> {
  return requestJson("/api/v1/benchmarks/dry-run", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function startBenchmark(
  payload: BenchmarkConfigurationDTO,
  signal?: AbortSignal,
): Promise<BenchmarkSessionDTO> {
  return requestJson("/api/v1/benchmarks/sessions", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchBenchmarkSessions(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<BenchmarkSessionListDTO> {
  return requestJson(
    `/api/v1/benchmarks/sessions?limit=${limit}&offset=${offset}`,
    { method: "GET", signal },
  );
}

export function fetchBenchmarkSession(
  sessionId: string,
  signal?: AbortSignal,
): Promise<BenchmarkSessionDTO> {
  return requestJson(`/api/v1/benchmarks/sessions/${encodeURIComponent(sessionId)}`, {
    method: "GET",
    signal,
  });
}

export function fetchBenchmarkResults(
  sessionId: string,
  signal?: AbortSignal,
): Promise<BenchmarkResultDTO[]> {
  return requestJson(
    `/api/v1/benchmarks/sessions/${encodeURIComponent(sessionId)}/results`,
    { method: "GET", signal },
  );
}

export function cancelBenchmark(sessionId: string): Promise<BenchmarkSessionDTO> {
  return requestJson(
    `/api/v1/benchmarks/sessions/${encodeURIComponent(sessionId)}/cancel`,
    { method: "POST" },
  );
}

export function resumeBenchmark(
  sessionId: string,
  payload: BenchmarkResumePayload,
): Promise<BenchmarkSessionDTO> {
  return requestJson(
    `/api/v1/benchmarks/sessions/${encodeURIComponent(sessionId)}/resume`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function getBenchmarkExportUrl(
  sessionId: string,
  format: "json" | "csv",
): string {
  return `${getApiBaseUrl()}/api/v1/benchmarks/sessions/${encodeURIComponent(sessionId)}/export.${format}`;
}

export type EvaluationMode = "deterministic_offline" | "mocked_fault_injection" | "live_or_mocked";

export interface UpgradedDatasetSummaryDTO {
  dataset_id: string;
  version: string;
  suite: "upgraded_v2";
  case_count: number;
  category_counts: Record<string, number>;
  evaluation_mode_counts: Record<string, number>;
  category_evaluation_modes: Record<string, EvaluationMode>;
  preserves_v1_suites: boolean;
}

export interface UpgradedPipelineBudgetProposalDTO {
  pipeline: BenchmarkPipeline;
  estimated_model_calls: number;
  deterministic_zero_call_cases: number;
  unsupported_cases: string[];
  model_provider: string | null;
  model_id: string | null;
  model_configured: boolean | null;
}

export interface UpgradedDryRunDTO {
  dataset_id: string;
  version: string;
  suite: "upgraded_v2";
  case_count: number;
  execution_pairs: number;
  optimization_preference: OptimizationPreference;
  estimated_total_model_calls: number;
  estimated_adaptive_calls_saved_vs_fixed_advanced: number;
  estimated_text_subset_calls_saved_vs_fixed_advanced: number;
  pipelines: UpgradedPipelineBudgetProposalDTO[];
  no_provider_requests_made: boolean;
  methodology_note: string;
}

export interface UpgradedLivePlanOptionDTO {
  plan_id: string;
  title: string;
  recommended: boolean;
  hard_max_external_attempts: number;
  estimated_external_attempts: number;
  optimization_preference: OptimizationPreference;
  pipelines: BenchmarkPipeline[];
  deterministic_offline_cases: string[];
  live_case_ids: string[];
  excluded_fault_injection_cases: string[];
  unsupported_cases: string[];
  stop_on_429: boolean;
  cooldown_seconds: number;
  rationale: string;
}

export interface UpgradedLiveExecutionPlansDTO {
  dataset_id: string;
  version: string;
  zero_live_calls_made: boolean;
  requires_explicit_owner_approval: boolean;
  exclusion_reason: string;
  plans: UpgradedLivePlanOptionDTO[];
}

export interface UpgradedBenchmarkMetricsDTO {
  pipeline: BenchmarkPipeline;
  case_count: number;
  overall_pass_rate: number;
  category_accuracy: Record<string, number>;
  model_calls: number | null;
  model_calls_saved_vs_advanced: number | null;
  deterministic_offload_rate: number | null;
  false_offload_rate: number | null;
  false_negative_offload_rate: number | null;
  truncation_occurrence_rate: number;
  truncation_recovery_success_rate: number | null;
  mean_latency_ms: number | null;
  median_latency_ms: number | null;
  p95_latency_ms: number | null;
  total_tokens: number | null;
  cost_coverage: number | null;
  unsupported_count: number;
  outage_count: number;
  evaluation_mode_breakdown: Record<string, Record<string, number | null>>;
}

export interface UpgradedCaseObservationDTO {
  case_id: string;
  category: string;
  evaluation_mode: EvaluationMode | null;
  pipeline: BenchmarkPipeline;
  execution_status: string;
  answer: string | null;
  correct: boolean;
  offloaded_to_calculator: boolean;
  should_offload_to_calculator: boolean;
  latency_ms: number | null;
  model_calls: number | null;
}

export interface UpgradedCohortSummaryDTO {
  evaluation_mode: EvaluationMode;
  case_ids: string[];
  pipelines: Record<string, UpgradedBenchmarkMetricsDTO>;
}

export interface UpgradedRunResponseDTO {
  run_id: string;
  created_at: string;
  dataset_id: string;
  version: string;
  execution_mode: "deterministic_only" | "mocked_transport" | "live_approved";
  plan_id: string;
  status: string;
  halted_reason: string | null;
  optimization_preference: OptimizationPreference;
  hard_max_external_calls: number;
  used_external_calls: number;
  used_http_attempts: number;
  elapsed_seconds: number;
  total_pairs_planned: number;
  total_pairs_executed: number;
  production_db_mutated: boolean;
  historical_v1_sessions_preserved: boolean;
  cohorts: UpgradedCohortSummaryDTO[];
  pipeline_metrics: Record<string, UpgradedBenchmarkMetricsDTO>;
  observations: UpgradedCaseObservationDTO[];
}

export interface UpgradedEvidenceStatusDTO {
  status: "available" | "not_run_yet";
  live_evaluation_pending: boolean;
  message: string;
  evidence: UpgradedRunResponseDTO | null;
}

export interface Phase11OfflineSummaryDTO {
  status: "available" | "unavailable";
  evidence_type: string | null;
  external_api_calls_made: number | null;
  case_count: number | null;
  additional_cases_offloaded_at_zero_model_calls: number | null;
  baseline_v1_1_0: Record<string, number | string | null> | null;
  upgraded_phase_11: Record<string, number | string | null> | null;
}

export interface Phase11FailureScenarioDeltaDTO {
  scenario_id: string;
  name: string;
  expected_failure_category: string;
  baseline_status: string | null;
  upgraded_status: string | null;
  baseline_escalations: number | null;
  upgraded_escalations: number | null;
  upgraded_reused_tool_outputs: string[];
  unique_provider_configs_upgraded: boolean | null;
  budget_compliance: boolean | null;
  incomplete_never_verified: boolean | null;
}

export interface Phase11FailureRecoverySummaryDTO {
  status: "available" | "unavailable";
  evidence_type: string | null;
  external_api_calls_made: number | null;
  scenario_count: number | null;
  baseline_v1_1_0: Record<string, number | string | boolean | null> | null;
  upgraded_phase_11: Record<string, number | string | boolean | null> | null;
  scenario_deltas: Phase11FailureScenarioDeltaDTO[];
}

export interface Phase11FeedbackSummaryDTO {
  status: "available" | "unavailable";
  evidence_type: string | null;
  is_simulated: boolean;
  external_api_calls_made: number | null;
  production_db_check: Record<string, number | boolean> | null;
  current_thresholds: Record<string, number> | null;
  scenarios: Array<{
    scenario: string;
    selected?: string;
    expected?: string;
    passed?: boolean;
    policy_flips?: number;
    reason?: string;
  }>;
  sensitivity_sweep: Array<{
    correctness_floor: number;
    mediocre_60pct_vs_unmeasured?: string;
    prevented_weak_promotion?: boolean;
    adapted_from_20pct_failing?: boolean;
  }>;
  threshold_assessment: string | null;
}

export interface Phase11EvidenceBundleDTO {
  offline_arithmetic: Phase11OfflineSummaryDTO;
  failure_recovery: Phase11FailureRecoverySummaryDTO;
  feedback_optimizer: Phase11FeedbackSummaryDTO;
  v2_live_evidence: UpgradedEvidenceStatusDTO;
}

export function fetchV2Dataset(signal?: AbortSignal): Promise<UpgradedDatasetSummaryDTO> {
  return requestJson("/api/v1/benchmarks/v2/dataset", { method: "GET", signal });
}

export function dryRunV2Benchmark(
  optimizationPreference: OptimizationPreference,
  signal?: AbortSignal,
): Promise<UpgradedDryRunDTO> {
  return requestJson(
    `/api/v1/benchmarks/v2/dry-run?optimization_preference=${encodeURIComponent(optimizationPreference)}`,
    { method: "POST", signal },
  );
}

export function fetchV2LivePlans(signal?: AbortSignal): Promise<UpgradedLiveExecutionPlansDTO> {
  return requestJson("/api/v1/benchmarks/v2/live-plans", { method: "GET", signal });
}

export function runV2DeterministicBenchmark(
  optimizationPreference: OptimizationPreference,
): Promise<UpgradedRunResponseDTO> {
  return requestJson("/api/v1/benchmarks/v2/run", {
    method: "POST",
    body: JSON.stringify({
      mode: "deterministic_only",
      owner_approved: false,
      plan_id: "deterministic_subset",
      pipelines: ["adaptive"],
      optimization_preference: optimizationPreference,
      hard_max_external_calls: 0,
      stop_on_429: true,
    }),
  });
}

export function fetchPhase11Evidence(signal?: AbortSignal): Promise<Phase11EvidenceBundleDTO> {
  return requestJson("/api/v1/benchmarks/phase11-evidence", { method: "GET", signal });
}
