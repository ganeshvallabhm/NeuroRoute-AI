"""Pydantic API contracts for Phase 1 components, tools, documents, complexity, and telemetry."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.components.base import ComponentDescriptor
from app.engine.estimator import ComplexityAnalysisOutput
from app.tools.calculator import MAX_EXPRESSION_LENGTH
from app.tools.retriever import RetrievalOutput
from app.tools.vision import VisionOutput


class ComponentsListResponse(BaseModel):
    """Response listing all registered allowlisted computational components."""

    components: list[ComponentDescriptor]
    total_count: int


class CalculatorExecuteRequest(BaseModel):
    """Request to evaluate a mathematical expression deterministically without an LLM."""

    expression: str = Field(
        min_length=1,
        max_length=MAX_EXPRESSION_LENGTH,
        examples=["247 * 36"],
    )


class CalculatorExecuteResponse(BaseModel):
    """Result of safe AST-validated deterministic calculation."""

    run_id: str
    expression: str
    result: int | float
    formatted_result: str
    evaluated_without_llm: bool
    duration_ms: float


class DocumentUploadResponse(BaseModel):
    """Metadata returned after validating, chunking, and persisting a TXT/PDF document."""

    run_id: str
    document_id: str
    filename: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    page_count: int
    chunk_count: int
    character_count: int
    status: str
    duration_ms: float
    created_at: datetime


class DocumentSummaryItem(BaseModel):
    """Compact summary of an indexed document stored in SQLite."""

    document_id: str
    filename: str
    content_type: str
    file_size_bytes: int
    page_count: int
    chunk_count: int
    character_count: int
    status: str
    created_at: datetime


class DocumentsListResponse(BaseModel):
    """List of uploaded documents stored in SQLite."""

    documents: list[DocumentSummaryItem]
    total_count: int


class DocumentChunkItem(BaseModel):
    """Individual indexed passage chunk belonging to a document."""

    chunk_id: str
    chunk_index: int
    page_number: int | None
    content: str
    token_count: int


class DocumentDetailResponse(BaseModel):
    """Detailed document record including indexed chunks."""

    document_id: str
    filename: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    page_count: int
    chunk_count: int
    character_count: int
    status: str
    created_at: datetime
    chunks: list[DocumentChunkItem]


class DocumentRetrieveRequest(BaseModel):
    """Query request for lexical TF-IDF document passage retrieval."""

    query: str = Field(min_length=1, max_length=2000, examples=["adaptive routing latency budget"])
    document_ids: list[str] | None = Field(default=None, max_length=50)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.05, ge=0.0, le=1.0)


class DocumentRetrieveResponse(BaseModel):
    """Ranked lexical TF-IDF passages and telemetry run ID."""

    run_id: str
    retrieval: RetrievalOutput


class ComplexityAnalyzeRequest(BaseModel):
    """Request to analyze query complexity, modality, tools, and verification needs."""

    query: str = Field(
        min_length=1,
        max_length=8000,
        examples=["Based on the uploaded document, calculate 247 * 36 and verify the total."],
    )
    has_image: bool = False
    document_ids: list[str] | None = Field(default=None, max_length=50)
    require_structured_output: bool | None = None


class ComplexityAnalyzeResponse(BaseModel):
    """Explainable heuristic complexity estimation with run ID."""

    run_id: str
    analysis: ComplexityAnalysisOutput


class VisionAnalyzeResponse(BaseModel):
    """Result of bounded PNG/JPEG validation and vision model inference."""

    run_id: str
    vision: VisionOutput


class TelemetryExecutionItem(BaseModel):
    """Single persisted component execution telemetry record."""

    execution_id: str
    component_id: str
    component_category: str
    provider: str | None
    model_id: str | None
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None
    provider_total_tokens: int | None
    raw_usage: dict[str, Any] | None
    actual_billed_cost_usd: float | None
    estimated_equivalent_cost_usd: float | None
    cost_status: str
    status: str
    error_category: str | None
    error_message: str | None
    created_at: datetime


class TelemetryVerificationItem(BaseModel):
    """Persisted verification or escalation event record."""

    event_id: str
    event_type: str
    stage: str
    passed: bool | None
    confidence_score: float | None
    from_component_id: str | None
    to_component_id: str | None
    reason: str
    created_at: datetime


class TelemetryRunSummary(BaseModel):
    """Summary of a persisted execution run."""

    run_id: str
    endpoint: str
    request_summary: str
    status: str
    complexity_tier: str | None
    complexity_score: float | None
    total_latency_ms: float | None
    total_prompt_tokens: int | None
    total_completion_tokens: int | None
    total_thinking_tokens: int | None
    total_tokens: int | None
    actual_billed_cost_usd: float | None
    estimated_equivalent_cost_usd: float | None
    cost_status: str
    error_category: str | None
    error_message: str | None
    created_at: datetime


class TelemetryRunDetail(TelemetryRunSummary):
    """Full run detail including component executions and verification events."""

    executions: list[TelemetryExecutionItem]
    verification_events: list[TelemetryVerificationItem]


class TelemetryRunsListResponse(BaseModel):
    """Paginated list of persisted runs."""

    runs: list[TelemetryRunSummary]
    total_count: int


class ComponentTelemetryStat(BaseModel):
    """Per-component execution count and latency aggregation."""

    component_id: str
    component_category: str
    execution_count: int
    success_count: int
    error_count: int
    avg_latency_ms: float


class CostCoverageSummary(BaseModel):
    """Cost coverage status across persisted model executions."""

    value: float | None
    known_model_calls: int
    unknown_model_calls: int
    complete: bool


class TelemetrySummaryResponse(BaseModel):
    """Aggregated telemetry overview across all persisted SQLite runs."""

    total_runs: int
    total_component_executions: int
    runs_by_status: dict[str, int]
    total_input_tokens: int
    total_output_tokens: int
    total_thinking_tokens: int
    total_provider_reported_tokens: int
    total_actual_billed_cost_usd: float | None
    total_estimated_equivalent_cost_usd: float | None
    unknown_cost_execution_count: int
    usage_missing_count: int = 0
    cost_coverage: CostCoverageSummary | None = None
    components: list[ComponentTelemetryStat]
