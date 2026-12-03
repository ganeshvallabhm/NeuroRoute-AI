"""SQLite ORM models for inference runs, component executions, documents, and Phase 2 hooks."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _uuid_hex() -> str:
    return uuid4().hex


class InferenceRun(Base):
    """Top-level record for an API inference, tool, analysis, or verification run."""

    __tablename__ = "inference_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    endpoint: Mapped[str] = mapped_column(String(128), index=True)
    request_summary: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(32), index=True)
    complexity_tier: Mapped[str | None] = mapped_column(String(64), nullable=True)
    complexity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_thinking_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_billed_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_equivalent_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_status: Mapped[str] = mapped_column(String(32), default="unknown")
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    executions: Mapped[list["ComponentExecution"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="ComponentExecution.created_at",
    )
    verification_events: Mapped[list["VerificationEscalationEvent"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="VerificationEscalationEvent.created_at",
    )
    workflow_detail: Mapped["WorkflowRunDetail | None"] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        uselist=False,
    )


class WorkflowRunDetail(Base):
    """Persisted Phase 2 workflow graph, revisions, confidence, and budget metadata."""

    __tablename__ = "workflow_run_details"

    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("inference_runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    optimization_preference: Mapped[str] = mapped_column(String(32))
    workflow_json: Mapped[str] = mapped_column(Text)
    revisions_json: Mapped[str] = mapped_column(Text, default="[]")
    confidence_json: Mapped[str] = mapped_column(Text)
    budget_json: Mapped[str] = mapped_column(Text)
    termination_reason: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    run: Mapped["InferenceRun"] = relationship(back_populates="workflow_detail")


class RoutingFeedbackStat(Base):
    """Aggregated historical performance grouped by capability_key and component_id."""

    __tablename__ = "routing_feedback_stats"
    __table_args__ = (
        UniqueConstraint("capability_key", "component_id", name="uq_routing_feedback_capability_component"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    capability_key: Mapped[str] = mapped_column(String(128), index=True)
    component_id: Mapped[str] = mapped_column(String(64), index=True)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    verified_correct_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_count: Mapped[int] = mapped_column(Integer, default=0)
    escalation_count: Mapped[int] = mapped_column(Integer, default=0)
    total_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class InferenceFeedback(Base):
    """Explicit user/evaluator correctness feedback linked to an InferenceRun."""

    __tablename__ = "inference_feedback"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_inference_feedback_run_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("inference_runs.id", ondelete="CASCADE"),
        index=True,
    )
    is_correct: Mapped[bool] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class ComponentExecution(Base):
    """Per-component execution telemetry record linked to an InferenceRun."""

    __tablename__ = "component_executions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("inference_runs.id", ondelete="CASCADE"),
        index=True,
    )
    component_id: Mapped[str] = mapped_column(String(64), index=True)
    component_category: Mapped[str] = mapped_column(String(32), index=True)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float)
    http_attempts: Mapped[int] = mapped_column(Integer, default=1)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thinking_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider_total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_usage_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    actual_billed_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_equivalent_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_status: Mapped[str] = mapped_column(String(32), default="unknown")
    status: Mapped[str] = mapped_column(String(32), index=True)
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)

    run: Mapped["InferenceRun"] = relationship(back_populates="executions")


class DocumentRecord(Base):
    """Persisted metadata for uploaded TXT and PDF documents."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    original_filename: Mapped[str] = mapped_column(String(255))
    safe_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(64))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer)
    character_count: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="indexed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.chunk_index",
    )


class DocumentChunk(Base):
    """Indexed text chunk belonging to a persisted DocumentRecord."""

    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    document_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    token_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    document: Mapped["DocumentRecord"] = relationship(back_populates="chunks")


class VerificationEscalationEvent(Base):
    """Telemetry table reserved for verification passes and Phase 2 escalation events."""

    __tablename__ = "verification_escalation_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid_hex)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("inference_runs.id", ondelete="CASCADE"),
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str] = mapped_column(String(64))
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    from_component_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    to_component_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(String(512))
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, index=True)

    run: Mapped["InferenceRun"] = relationship(back_populates="verification_events")


class BenchmarkSessionRecord(Base):
    """Isolated benchmark run configuration, lifecycle, progress, and aggregate metrics."""

    __tablename__ = "benchmark_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(128))
    dataset_version: Mapped[str] = mapped_column(String(32))
    suite: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32), index=True)
    configuration_json: Mapped[str] = mapped_column(Text)
    model_configuration_json: Mapped[str] = mapped_column(Text)
    progress_completed: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer)
    elapsed_execution_ms: Mapped[float] = mapped_column(Float, default=0.0)
    current_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_pipeline: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reserved_model_calls: Mapped[int] = mapped_column(Integer, default=0)
    estimated_model_calls: Mapped[int] = mapped_column(Integer)
    maximum_model_calls: Mapped[int] = mapped_column(Integer)
    aggregates_json: Mapped[str] = mapped_column(Text, default="{}")
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["BenchmarkResultRecord"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="BenchmarkResultRecord.created_at",
    )


class BenchmarkResultRecord(Base):
    """Persisted actual execution result for one unique benchmark case and pipeline pair."""

    __tablename__ = "benchmark_results"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "case_id",
            "pipeline",
            name="uq_benchmark_result_session_case_pipeline",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("benchmark_sessions.id", ondelete="CASCADE"),
        index=True,
    )
    case_id: Mapped[str] = mapped_column(String(64), index=True)
    pipeline: Mapped[str] = mapped_column(String(32), index=True)
    category: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    grade_json: Mapped[str] = mapped_column(Text)
    model_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    logical_model_calls: Mapped[int | None] = mapped_column(Integer, nullable=True)
    budget_model_calls: Mapped[int] = mapped_column(Integer, default=0)
    http_attempts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thinking_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    escalations: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_status: Mapped[str] = mapped_column(String(32), default="unknown")
    actual_billed_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_equivalent_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    session: Mapped["BenchmarkSessionRecord"] = relationship(back_populates="results")
