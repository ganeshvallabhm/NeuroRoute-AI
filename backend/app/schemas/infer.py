"""Strongly typed Phase 2 adaptive inference, DAG, verification, confidence, and feedback schemas."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.engine.estimator import ComplexityAnalysisOutput

OptimizationPreference = Literal["speed", "balanced", "cost_efficiency", "reliability"]
NodeStatus = Literal["pending", "running", "completed", "failed", "skipped", "cancelled", "superseded"]
ExecutionStatus = Literal[
    "completed",
    "partial",
    "failed",
    "budget_exhausted",
    "insufficient_evidence",
    "verification_failed",
]
AssuranceState = Literal[
    "verified",
    "unverified_low_risk",
    "verification_failed",
    "abstained",
    "unverified",
    "insufficient_evidence",
    "failed",
    "unknown",
]


class InferRequest(BaseModel):
    """Adaptive inference request supporting text, documents, image, and budget controls."""

    query: str = Field(min_length=1, max_length=8000)
    document_ids: list[str] | None = Field(default=None, max_length=50)
    image_base64: str | None = Field(default=None, max_length=15_000_000)
    image_content_type: str | None = None
    optimization_preference: OptimizationPreference = "balanced"
    max_model_calls: int = Field(default=4, ge=0, le=20)
    max_execution_seconds: float = Field(default=30.0, gt=0.5, le=120.0)
    max_token_budget: int = Field(default=8000, ge=64, le=100000)
    max_escalations: int = Field(default=2, ge=0, le=5)
    require_structured_output: bool | None = None

    @field_validator("query")
    @classmethod
    def _reject_whitespace_only_query(cls, value: str) -> str:
        """Reject whitespace-only inference inputs while preserving valid query content."""
        if not value.strip():
            raise ValueError("Query must not be empty or whitespace-only.")
        return value


class WorkflowNodeSpec(BaseModel):
    """Single computational node in a generated execution DAG."""

    node_id: str
    component_id: str
    input_params: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    output_bindings: dict[str, str] = Field(default_factory=dict)
    required_capabilities: list[str] = Field(default_factory=list)
    timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    status: NodeStatus = "pending"
    resource_constraints: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float | None = None
    error_message: str | None = None


class WorkflowEdge(BaseModel):
    """Directed dependency edge between two workflow nodes."""

    source: str
    target: str
    binding: str | None = None


class WorkflowGraph(BaseModel):
    """Validated Directed Acyclic Graph representing an inference plan."""

    graph_id: str
    revision: int = 0
    nodes: list[WorkflowNodeSpec]
    edges: list[WorkflowEdge]
    rationale: str


class EvidenceCitation(BaseModel):
    """Retrieved passage citation linked to a persisted document chunk."""

    document_id: str
    chunk_id: str
    source_filename: str
    page_number: int | None = None
    relevance_score: float
    excerpt: str


class VerificationCheckResult(BaseModel):
    """Outcome of a task-specific verification check."""

    check_name: str
    check_type: Literal[
        "deterministic",
        "citation",
        "structured_json",
        "heuristic_model",
        "vision_structural",
    ]
    passed: bool | None
    details: str
    is_independent: bool = True
    answer_candidate_id: str | None = None
    graph_revision: int | None = None


class ConfidenceSignal(BaseModel):
    """Observable signal contributing to heuristic confidence estimation."""

    signal: str
    value: float | None
    weight: float
    explanation: str


class ConfidenceReport(BaseModel):
    """Explainable, explicitly uncalibrated heuristic confidence assessment."""

    score: float | None
    level: Literal["high", "medium", "low", "insufficient", "unknown", "unverified"]
    is_heuristic: bool = True
    signals: list[ConfidenceSignal]
    applied_rules: list[str]
    missing_evidence: list[str]
    known_limitations: list[str]


class StrategyTransitionDTO(BaseModel):
    """Structured record of an adaptive strategy transition during escalation or recovery."""

    attempt: int
    previous_strategy: str
    failure_reason: str
    failure_category: str | None = None
    new_strategy: str
    escalation_reason: str
    reused_node_ids: list[str] = Field(default_factory=list)
    remaining_budget: dict[str, Any] = Field(default_factory=dict)
    outcome: Literal["succeeded", "failed", "partial", "halted"] = "failed"


class EscalationEventDTO(BaseModel):
    """Record of a bounded corrective escalation attempt."""

    attempt: int
    trigger_reason: str
    action_taken: str
    added_node_ids: list[str]
    succeeded: bool
    failure_category: str | None = None
    previous_strategy: str | None = None
    new_strategy: str | None = None
    reused_node_ids: list[str] = Field(default_factory=list)
    remaining_budget: dict[str, Any] = Field(default_factory=dict)


class BudgetUsageSummary(BaseModel):
    """Enforced computational budget limits and reconciled consumption."""

    max_model_calls: int
    used_model_calls: int
    max_execution_seconds: float
    elapsed_seconds: float
    max_token_budget: int
    used_total_tokens: int
    max_escalations: int
    used_escalations: int
    http_attempts: int = 0
    note: str = (
        "Provider-reported total tokens are reconciled after execution; exact provider-side "
        "token usage cannot be hard-capped mid-flight."
    )


class RoutingDecisionSummaryDTO(BaseModel):
    """Structured, non-CoT system explanation of routing, budgeting, and stopping decisions."""

    detected_task_types: list[str] = Field(default_factory=list)
    complexity_band: str = "Unknown"
    complexity_score: float | None = None
    complexity_signals: list[str] = Field(default_factory=list)
    selected_components: list[str] = Field(default_factory=list)
    routing_rationale: str = "Unknown"
    budget_allocation: str = "Unknown"
    avoided_calls_reason: str = "Unknown"
    verification_outcome: str = "Unknown"
    escalation_trigger: str = "None"
    strategy_changes: list[str] = Field(default_factory=list)
    final_stopping_reason: str = "Unknown"
    is_legacy_partial: bool = False


class InferResponse(BaseModel):
    """Full adaptive inference response including workflow graph, verification, and telemetry."""

    run_id: str
    request_analysis: ComplexityAnalysisOutput
    workflow_graph: WorkflowGraph
    graph_revisions: list[WorkflowGraph] = Field(default_factory=list)
    final_answer: str | None
    final_answer_node_id: str | None = None
    assurance_state: AssuranceState = "unknown"
    answer_assurance: AssuranceState = "unknown"
    partial_results: dict[str, Any] = Field(default_factory=dict)
    evidence_citations: list[EvidenceCitation] = Field(default_factory=list)
    verification_results: list[VerificationCheckResult] = Field(default_factory=list)
    confidence: ConfidenceReport
    escalation_events: list[EscalationEventDTO] = Field(default_factory=list)
    strategy_transitions: list[StrategyTransitionDTO] = Field(default_factory=list)
    routing_decision_summary: RoutingDecisionSummaryDTO | None = None
    execution_status: ExecutionStatus
    total_latency_ms: float
    model_calls: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    thinking_tokens: int | None = None
    total_tokens: int | None = None
    cost_status: str = "unknown"
    actual_billed_cost_usd: float | None = None
    estimated_equivalent_cost_usd: float | None = None
    cost_coverage: dict[str, Any] = Field(default_factory=dict)
    usage_missing_count: int = 0
    budget_usage: BudgetUsageSummary
    termination_reason: str
    termination_reason_code: str = "completed_initial_workflow"
    error_category: str | None = None
    error_message: str | None = None
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    """Explicit correctness feedback submitted for historical routing optimization."""

    run_id: str = Field(min_length=1, max_length=64)
    is_correct: bool
    notes: str | None = Field(default=None, max_length=500)


class FeedbackResponse(BaseModel):
    """Confirmation of persisted feedback and updated routing statistics."""

    feedback_id: str
    run_id: str
    is_correct: bool
    updated_capability_keys: list[str]
    created_at: datetime


class RoutingPolicyStatDTO(BaseModel):
    """Aggregated historical performance and policy eligibility for a capability/component."""

    capability_key: str
    component_id: str
    sample_count: int
    verified_correct_count: int
    failure_count: int
    escalation_count: int
    avg_latency_ms: float
    avg_tokens: float
    correctness_rate: float | None
    eligible_for_routing: bool


class PolicyAuditEntryDTO(BaseModel):
    """Audit record documenting a historical routing policy change or stability retention."""

    capability_key: str
    preference: OptimizationPreference
    previous_component: str
    selected_component: str
    score_margin: float | None = None
    reason: str
    recorded_at: datetime


class OptimizerEvaluationStepDTO(BaseModel):
    """Single step from the isolated 6-step optimizer lifecycle evaluation."""

    step: int
    title: str
    capability_key: str
    selected_component: str
    expected_component: str
    passed: bool
    details: str
    correctness_rate_before: float | None = None
    correctness_rate_after: float | None = None


class OptimizerEvaluationResponse(BaseModel):
    """Result of running the 6-step feedback optimization evaluation in an isolated temp DB."""

    is_simulated: bool = True
    environment: str = "isolated_in_memory_sqlite"
    production_db_mutated: bool = False
    model_api_calls_made: int = 0
    methodology_note: str
    min_sample_threshold: int
    switch_margin_threshold: float
    correctness_floor: float
    before_selected_component: str
    after_selected_component: str
    before_correctness_rate: float
    after_correctness_rate: float
    steps: list[OptimizerEvaluationStepDTO]
    policy_audit_history: list[PolicyAuditEntryDTO]
    final_stats: list[RoutingPolicyStatDTO]
    limitations: list[str]


class RoutingPolicyResponse(BaseModel):
    """Current historical routing optimizer statistics, policy thresholds, and audit log."""

    min_sample_threshold: int
    switch_margin_threshold: float = 0.08
    correctness_floor: float = 0.55
    stats: list[RoutingPolicyStatDTO]
    audit_history: list[PolicyAuditEntryDTO] = Field(default_factory=list)
