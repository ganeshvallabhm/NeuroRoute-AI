"""Validated API contracts for benchmark planning, execution, and exports."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.benchmark.evaluator import BenchmarkSuite

BenchmarkPipeline = Literal["fixed_lightweight", "fixed_advanced", "adaptive"]
BenchmarkSessionStatus = Literal[
    "queued",
    "running",
    "completed",
    "cancelled",
    "failed",
    "resource_limit",
    "quota_exhausted",
]


class BenchmarkConfiguration(BaseModel):
    """Bounded controls for an explicitly requested benchmark session."""

    model_config = ConfigDict(extra="forbid")

    suite: BenchmarkSuite = "smoke"
    dataset_version: str = Field(default="1.0.0", pattern=r"^\d+\.\d+\.\d+$")
    max_model_calls: int = Field(default=100, ge=1, le=500)
    max_execution_seconds: float = Field(default=900, gt=0, le=3600)
    case_timeout_seconds: float = Field(default=90, gt=1, le=120)
    max_provider_attempts: int = Field(default=2, ge=1, le=4)
    pacing_seconds: float = Field(default=0, ge=0, le=60)
    optimization_preference: Literal["speed", "balanced", "cost_efficiency", "reliability"] = (
        "balanced"
    )


class BenchmarkResumeRequest(BaseModel):
    """Optional increased limits when explicitly resuming a partial session."""

    model_config = ConfigDict(extra="forbid")

    max_model_calls: int | None = Field(default=None, ge=1, le=500)
    max_execution_seconds: float | None = Field(default=None, gt=0, le=3600)


class PipelineEstimate(BaseModel):
    """Dry-run estimated calls and modality availability for one pipeline."""

    pipeline: BenchmarkPipeline
    estimated_model_calls: int
    unsupported_cases: list[str]
    model_provider: str | None
    model_id: str | None
    model_configured: bool | None


class BenchmarkDryRunResponse(BaseModel):
    """Non-executing benchmark plan and enforced resource ceilings."""

    suite: BenchmarkSuite
    dataset_id: str
    dataset_version: str
    case_count: int
    execution_pairs: int
    pipelines: list[PipelineEstimate]
    estimated_model_calls: int
    maximum_permitted_model_calls: int
    max_execution_seconds: float
    max_provider_attempts_per_call: int
    sequential: bool = True
    no_provider_requests_made: bool = True
    estimate_methodology: str


class BenchmarkDatasetSummary(BaseModel):
    """Available validated dataset metadata without case answer keys."""

    dataset_id: str
    version: str
    suite: BenchmarkSuite
    case_count: int
    category_counts: dict[str, int]


class BenchmarkResultResponse(BaseModel):
    """One persisted measured or explicitly unsupported pipeline/case result."""

    result_id: str
    case_id: str
    pipeline: BenchmarkPipeline
    category: str
    status: str
    answer: str | None
    grade: dict[str, object]
    model_provider: str | None
    model_id: str | None
    logical_model_calls: int | None
    budget_model_calls_reserved: int
    http_attempts: int | None
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None
    total_tokens: int | None
    provider_total_tokens: int | None
    escalations: int | None
    cost_status: str
    actual_billed_cost_usd: float | None
    estimated_equivalent_cost_usd: float | None
    error_category: str | None
    error_message: str | None


class BenchmarkSessionResponse(BaseModel):
    """Persisted benchmark session status, progress, configuration, and aggregates."""

    session_id: str
    dataset_id: str
    dataset_version: str
    suite: BenchmarkSuite
    status: BenchmarkSessionStatus
    configuration: dict[str, object]
    model_configuration: dict[str, object]
    progress_completed: int
    progress_total: int
    current_case_id: str | None
    current_pipeline: BenchmarkPipeline | None
    elapsed_execution_ms: float
    estimated_model_calls: int
    maximum_model_calls: int
    aggregates: dict[str, object]
    error_message: str | None
    created_at: str
    started_at: str | None
    completed_at: str | None


class BenchmarkSessionListResponse(BaseModel):
    """Paginated-safe compact list of previous benchmark sessions."""

    sessions: list[BenchmarkSessionResponse]
