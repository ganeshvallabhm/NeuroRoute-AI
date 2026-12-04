"""Sequential benchmark orchestration, bounded execution, SQLite persistence, and exports."""

from __future__ import annotations

import asyncio
import base64
from collections import Counter
from datetime import UTC, datetime
import csv
import hashlib
import io
import json
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.base import AdapterError, ModelMessage, ModelRequest
from app.adapters.registry import AdapterRegistry
from app.benchmark.evaluator import (
    BenchmarkObservation,
    grade_case,
    load_dataset,
    summarize_observations,
)
from app.benchmark.schemas import (
    BenchmarkConfiguration,
    BenchmarkDryRunResponse,
    BenchmarkPipeline,
    BenchmarkResultResponse,
    BenchmarkSessionListResponse,
    BenchmarkSessionResponse,
    BenchmarkSessionStatus,
    BenchmarkResumeRequest,
    BenchmarkDatasetSummary,
    PipelineEstimate,
)
from app.core.config import Settings
from app.db.database import session_scope
from app.db.models import (
    BenchmarkResultRecord,
    BenchmarkSessionRecord,
    DocumentRecord,
)
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.schemas.infer import InferRequest
from app.services.reliability import ModelCallGuard, sanitize_error_message
from app.services.telemetry import resolve_usage_costs
from app.tools.ingestion import DocumentIngestionService

_PIPELINES: tuple[BenchmarkPipeline, ...] = (
    "fixed_lightweight",
    "fixed_advanced",
    "adaptive",
)
_ASSET_ROOT = Path(__file__).resolve().parents[2] / "benchmarks" / "v1"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json_object(value: str) -> dict[str, Any]:
    parsed = json.loads(value)
    return parsed if isinstance(parsed, dict) else {}


class BenchmarkSessionConflict(RuntimeError):
    """Raised when an active benchmark session already owns the runner."""


class BenchmarkNotFound(KeyError):
    """Raised when a requested benchmark session does not exist."""


class BenchmarkStateError(ValueError):
    """Raised when a requested session lifecycle transition is not permitted."""


class BenchmarkRunner:
    """Runs fixed model baselines and the real adaptive orchestrator sequentially."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        orchestrator: AdaptiveInferenceOrchestrator,
        adapter_registry: AdapterRegistry,
        ingestion: DocumentIngestionService,
        settings: Settings,
        call_guard: ModelCallGuard,
    ) -> None:
        self._session_factory = session_factory
        self._orchestrator = orchestrator
        self._adapter_registry = adapter_registry
        self._ingestion = ingestion
        self._settings = settings
        self._call_guard = call_guard
        self._lock = asyncio.Lock()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._execution_clock: dict[str, tuple[float, float]] = {}
        self._recover_interrupted_sessions()

    def _recover_interrupted_sessions(self) -> None:
        """Mark prior-process sessions resumable and account conservatively for active calls."""
        with session_scope(self._session_factory) as session:
            rows = list(
                session.execute(
                    select(BenchmarkSessionRecord).where(
                        BenchmarkSessionRecord.status.in_(("queued", "running"))
                    )
                ).scalars()
            )
            interrupted = [
                (
                    row.id,
                    row.suite,
                    row.current_case_id,
                    row.current_pipeline,
                    row.reserved_model_calls,
                )
                for row in rows
            ]
            for row in rows:
                row.status = "failed"
                row.error_message = "Session interrupted by process restart; resume is available."
                row.completed_at = _utcnow()

        for session_id, suite, case_id, pipeline, reserved_calls in interrupted:
            self._record_interrupted_pair(
                session_id,
                suite,
                case_id,
                pipeline,
                reserved_calls,
            )

    def _record_interrupted_pair(
        self,
        session_id: str,
        suite: str,
        case_id: str | None,
        pipeline: str | None,
        reserved_calls: int,
    ) -> None:
        """Persist unknown usage for an active pair before allowing it to be resumed."""
        if case_id is None or pipeline not in _PIPELINES:
            return
        dataset = load_dataset(suite)  # type: ignore[arg-type]
        case = next((item for item in dataset.cases if item.case_id == case_id), None)
        if case is None:
            return
        grade = grade_case(case, None, execution_status="failed")
        self._persist_result(
            session_id,
            {
                "id": uuid4().hex,
                "case_id": case.case_id,
                "pipeline": pipeline,
                "category": case.category,
                "status": "failed",
                "answer": None,
                "grade_json": grade.model_dump_json(),
                "model_provider": None,
                "model_id": None,
                "logical_model_calls": None,
                "budget_model_calls": reserved_calls,
                "http_attempts": None,
                "latency_ms": None,
                "total_tokens": None,
                "cost_status": "unknown",
                "actual_billed_cost_usd": None,
                "estimated_equivalent_cost_usd": None,
                "error_category": "interrupted",
                "error_message": (
                    "Execution ended while this pipeline was active; model-call use is unknown."
                ),
            },
        )
        self._refresh_progress_and_aggregates_sync(session_id)

    def _reserve_pair(self, session_id: str, case_id: str, pipeline: str, calls: int) -> None:
        """Persist a conservative model-call reservation before invoking any pipeline."""
        with session_scope(self._session_factory) as session:
            row = session.get(BenchmarkSessionRecord, session_id)
            if row is not None:
                row.current_case_id = case_id
                row.current_pipeline = pipeline
                row.reserved_model_calls = calls

    def list_datasets(self) -> list[BenchmarkDatasetSummary]:
        """Return available dataset versions and category counts without answer keys."""
        summaries: list[BenchmarkDatasetSummary] = []
        for suite in ("smoke", "full"):
            dataset = load_dataset(suite)  # type: ignore[arg-type]
            counts = Counter(case.category for case in dataset.cases)
            summaries.append(
                BenchmarkDatasetSummary(
                    dataset_id=dataset.dataset_id,
                    version=dataset.version,
                    suite=dataset.suite,
                    case_count=len(dataset.cases),
                    category_counts=dict(counts),
                )
            )
        return summaries

    def _model_configuration(self) -> dict[str, dict[str, str | bool]]:
        return {
            status.slot: {
                "provider": status.provider,
                "model_id": status.model_id,
                "configured": status.configured,
            }
            for status in self._adapter_registry.list_statuses()
        }

    def dry_run(self, configuration: BenchmarkConfiguration) -> BenchmarkDryRunResponse:
        """Calculate a deterministic call estimate and enforced cap without provider requests."""
        dataset = load_dataset(configuration.suite)
        if configuration.dataset_version != dataset.version:
            raise ValueError(
                f"Dataset version {configuration.dataset_version} is unavailable for suite "
                f"'{configuration.suite}'."
            )
        model_configuration = self._model_configuration()
        estimates: list[PipelineEstimate] = []
        for pipeline in _PIPELINES:
            if pipeline == "fixed_lightweight":
                slot = "lightweight"
            elif pipeline == "fixed_advanced":
                slot = "advanced"
            else:
                slot = None

            unsupported = [
                case.case_id for case in dataset.cases
                if case.category == "vision" and pipeline != "adaptive"
            ]
            if pipeline == "adaptive":
                vision_config = model_configuration["vision"]["configured"]
                if not vision_config:
                    unsupported.extend(
                        case.case_id for case in dataset.cases if case.category == "vision"
                    )

            if pipeline == "adaptive":
                # Planning estimate only; actual orchestration may add verification/escalation.
                if configuration.optimization_preference in {"speed", "cost_efficiency"}:
                    adaptive_weights = {
                        "arithmetic": 0,
                        "factual": 1,
                        "document": 1,
                        "compound": 1,
                        "json": 1,
                        "vision": 1,
                    }
                elif configuration.optimization_preference == "reliability":
                    adaptive_weights = {
                        "arithmetic": 0,
                        "factual": 2,
                        "document": 2,
                        "compound": 2,
                        "json": 2,
                        "vision": 1,
                    }
                else:
                    adaptive_weights = {
                        "arithmetic": 0,
                        "factual": 1,
                        "document": 1,
                        "compound": 2,
                        "json": 1,
                        "vision": 1,
                    }
                estimate = sum(
                    adaptive_weights[case.category]
                    for case in dataset.cases
                    if case.case_id not in unsupported
                )
            else:
                estimate = sum(
                    case.category != "vision"
                    and bool(model_configuration[slot]["configured"])
                    for case in dataset.cases
                )

            estimates.append(
                PipelineEstimate(
                    pipeline=pipeline,
                    estimated_model_calls=estimate,
                    unsupported_cases=unsupported,
                    model_provider=model_configuration[slot]["provider"] if slot else None,  # type: ignore[arg-type]
                    model_id=model_configuration[slot]["model_id"] if slot else None,  # type: ignore[arg-type]
                    model_configured=(
                        bool(model_configuration[slot]["configured"]) if slot else None
                    ),
                )
            )
        return BenchmarkDryRunResponse(
            suite=dataset.suite,
            dataset_id=dataset.dataset_id,
            dataset_version=dataset.version,
            case_count=len(dataset.cases),
            execution_pairs=len(dataset.cases) * len(_PIPELINES),
            pipelines=estimates,
            estimated_model_calls=sum(item.estimated_model_calls for item in estimates),
            maximum_permitted_model_calls=configuration.max_model_calls,
            max_execution_seconds=configuration.max_execution_seconds,
            max_provider_attempts_per_call=configuration.max_provider_attempts,
            estimate_methodology=(
                "Configured fixed pipelines estimate one model call per text case and zero for "
                "unsupported vision cases. Adaptive estimates initial plan calls by category; "
                "verification and escalation may increase actual calls. This estimate makes no "
                "provider request."
            ),
        )

    def _session_response(self, row: BenchmarkSessionRecord) -> BenchmarkSessionResponse:
        return BenchmarkSessionResponse(
            session_id=row.id,
            dataset_id=row.dataset_id,
            dataset_version=row.dataset_version,
            suite=row.suite,  # type: ignore[arg-type]
            status=row.status,  # type: ignore[arg-type]
            configuration=_json_object(row.configuration_json),
            model_configuration=_json_object(row.model_configuration_json),
            progress_completed=row.progress_completed,
            progress_total=row.progress_total,
            current_case_id=row.current_case_id,
            current_pipeline=row.current_pipeline,  # type: ignore[arg-type]
            elapsed_execution_ms=round(self._elapsed_session_seconds(row.id) * 1000, 2),
            estimated_model_calls=row.estimated_model_calls,
            maximum_model_calls=row.maximum_model_calls,
            aggregates=_json_object(row.aggregates_json),
            error_message=row.error_message,
            created_at=row.created_at.isoformat(),
            started_at=row.started_at.isoformat() if row.started_at else None,
            completed_at=row.completed_at.isoformat() if row.completed_at else None,
        )

    def get_session(self, session_id: str) -> BenchmarkSessionResponse:
        """Return persisted session configuration and progress."""
        with self._session_factory() as session:
            row = session.get(BenchmarkSessionRecord, session_id)
            if row is None:
                raise BenchmarkNotFound(session_id)
            return self._session_response(row)

    def list_sessions(self, *, limit: int = 20, offset: int = 0) -> BenchmarkSessionListResponse:
        """Return previous benchmark sessions newest-first."""
        with self._session_factory() as session:
            rows = list(
                session.execute(
                    select(BenchmarkSessionRecord)
                    .order_by(BenchmarkSessionRecord.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                ).scalars()
            )
        return BenchmarkSessionListResponse(
            sessions=[self._session_response(row) for row in rows]
        )

    def _result_response(self, row: BenchmarkResultRecord) -> BenchmarkResultResponse:
        grade = json.loads(row.grade_json)
        return BenchmarkResultResponse(
            result_id=row.id,
            case_id=row.case_id,
            pipeline=row.pipeline,  # type: ignore[arg-type]
            category=row.category,
            status=row.status,
            answer=row.answer,
            grade=grade if isinstance(grade, dict) else {},
            model_provider=row.model_provider,
            model_id=row.model_id,
            logical_model_calls=row.logical_model_calls,
            budget_model_calls_reserved=row.budget_model_calls,
            http_attempts=row.http_attempts,
            latency_ms=row.latency_ms,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            thinking_tokens=row.thinking_tokens,
            total_tokens=row.total_tokens,
            provider_total_tokens=row.total_tokens,
            escalations=row.escalations,
            cost_status=row.cost_status,
            actual_billed_cost_usd=row.actual_billed_cost_usd,
            estimated_equivalent_cost_usd=row.estimated_equivalent_cost_usd,
            error_category=row.error_category,
            error_message=row.error_message,
        )

    def get_results(self, session_id: str) -> list[BenchmarkResultResponse]:
        """Return persisted results for a session in deterministic dataset/pipeline order."""
        with self._session_factory() as session:
            if session.get(BenchmarkSessionRecord, session_id) is None:
                raise BenchmarkNotFound(session_id)
            rows = list(
                session.execute(
                    select(BenchmarkResultRecord)
                    .where(BenchmarkResultRecord.session_id == session_id)
                    .order_by(BenchmarkResultRecord.created_at, BenchmarkResultRecord.case_id)
                ).scalars()
            )
        return [self._result_response(row) for row in rows]

    async def start(self, configuration: BenchmarkConfiguration) -> BenchmarkSessionResponse:
        """Create and schedule one session after validating dataset and active-run exclusion."""
        dry_run = self.dry_run(configuration)
        dataset = load_dataset(configuration.suite)
        async with self._lock:
            if any(not task.done() for task in self._tasks.values()):
                raise BenchmarkSessionConflict("A benchmark session is already running.")
            session_id = uuid4().hex
            now = _utcnow()
            row = BenchmarkSessionRecord(
                id=session_id,
                dataset_id=dataset.dataset_id,
                dataset_version=dataset.version,
                suite=dataset.suite,
                status="queued",
                configuration_json=configuration.model_dump_json(),
                model_configuration_json=json.dumps(self._model_configuration(), sort_keys=True),
                progress_completed=0,
                progress_total=dry_run.execution_pairs,
                estimated_model_calls=dry_run.estimated_model_calls,
                maximum_model_calls=configuration.max_model_calls,
                aggregates_json="{}",
                created_at=now,
            )
            with session_scope(self._session_factory) as db_session:
                active = db_session.execute(
                    select(BenchmarkSessionRecord.id).where(
                        BenchmarkSessionRecord.status.in_(("queued", "running"))
                    )
                ).first()
                if active is not None:
                    raise BenchmarkSessionConflict("A benchmark session is already active.")
                db_session.add(row)
            self._cancel_events[session_id] = asyncio.Event()
            task = asyncio.create_task(self._run_session(session_id), name=f"benchmark-{session_id}")
            self._tasks[session_id] = task
            return self.get_session(session_id)

    async def cancel(self, session_id: str) -> BenchmarkSessionResponse:
        """Request safe cancellation after the current bounded case/pipeline pair."""
        self.get_session(session_id)
        event = self._cancel_events.get(session_id)
        task = self._tasks.get(session_id)
        if event is None or task is None or task.done():
            raise BenchmarkStateError("Benchmark session is not currently running.")
        event.set()
        return self.get_session(session_id)

    async def resume(
        self,
        session_id: str,
        request: BenchmarkResumeRequest | None = None,
    ) -> BenchmarkSessionResponse:
        """Resume a partial, non-quota session while skipping stored case/pipeline pairs."""
        overrides = request or BenchmarkResumeRequest()
        async with self._lock:
            row = self._get_session_record(session_id)
            if row.status == "failed" and row.current_case_id is not None:
                self._record_interrupted_pair(
                    row.id,
                    row.suite,
                    row.current_case_id,
                    row.current_pipeline,
                    row.reserved_model_calls,
                )
                row = self._get_session_record(session_id)
            if row.status not in {"cancelled", "resource_limit", "failed"}:
                raise BenchmarkStateError(
                    "Only cancelled, resource-limited, or failed sessions can be resumed."
                )
            if row.status == "failed" and row.error_message and "429" in row.error_message:
                raise BenchmarkStateError("Quota-exhausted sessions cannot be resumed.")
            if any(not task.done() for task in self._tasks.values()):
                raise BenchmarkSessionConflict("A benchmark session is already running.")
            if overrides.max_model_calls is not None:
                consumed = self._consumed_model_calls(session_id)
                if overrides.max_model_calls < consumed:
                    raise BenchmarkStateError("New model-call cap cannot be below calls consumed.")
                row.maximum_model_calls = overrides.max_model_calls
            configuration = BenchmarkConfiguration.model_validate(json.loads(row.configuration_json))
            if overrides.max_model_calls is not None:
                configuration.max_model_calls = overrides.max_model_calls
            if overrides.max_execution_seconds is not None:
                configuration.max_execution_seconds = overrides.max_execution_seconds
            row.configuration_json = configuration.model_dump_json()
            with session_scope(self._session_factory) as db_session:
                persisted = db_session.get(BenchmarkSessionRecord, session_id)
                if persisted is None:
                    raise BenchmarkNotFound(session_id)
                persisted.maximum_model_calls = row.maximum_model_calls
                persisted.configuration_json = row.configuration_json
                persisted.status = "queued"
                persisted.completed_at = None
                persisted.error_message = None
            self._cancel_events[session_id] = asyncio.Event()
            self._tasks[session_id] = asyncio.create_task(
                self._run_session(session_id), name=f"benchmark-{session_id}-resume"
            )
            return self.get_session(session_id)

    def _get_session_record(self, session_id: str) -> BenchmarkSessionRecord:
        with self._session_factory() as session:
            row = session.get(BenchmarkSessionRecord, session_id)
            if row is None:
                raise BenchmarkNotFound(session_id)
            return row

    def _consumed_model_calls(self, session_id: str) -> int:
        with self._session_factory() as session:
            calls = list(
                session.execute(
                    select(BenchmarkResultRecord.budget_model_calls).where(
                        BenchmarkResultRecord.session_id == session_id
                    )
                ).scalars()
            )
            row = session.get(BenchmarkSessionRecord, session_id)
            pending_reservation = row.reserved_model_calls if row is not None else 0
        return sum(calls) + pending_reservation

    def _pair_call_reservation(
        self,
        *,
        case: Any,
        pipeline: BenchmarkPipeline,
        remaining_model_calls: int,
    ) -> int:
        """Return the maximum budget this one sequential pipeline can consume."""
        if case.category == "vision" and pipeline != "adaptive":
            return 0
        if pipeline == "adaptive":
            if case.category == "vision" and not self._adapter_registry.get_adapter("vision").is_configured():
                return 0
            return min(20, remaining_model_calls)
        slot = "lightweight" if pipeline == "fixed_lightweight" else "advanced"
        return int(self._adapter_registry.get_adapter(slot).is_configured())

    def _elapsed_session_seconds(self, session_id: str) -> float:
        clock = self._execution_clock.get(session_id)
        if clock is None:
            return self._get_session_record(session_id).elapsed_execution_ms / 1000.0
        started_monotonic, elapsed_base = clock
        return elapsed_base + time.monotonic() - started_monotonic

    async def _run_session(self, session_id: str) -> None:
        started_monotonic = time.monotonic()
        try:
            with session_scope(self._session_factory) as session:
                row = session.get(BenchmarkSessionRecord, session_id)
                if row is None:
                    return
                row.status = "running"
                if row.started_at is None:
                    row.started_at = _utcnow()
                elapsed_base = row.elapsed_execution_ms / 1000.0
            self._execution_clock[session_id] = (time.monotonic(), elapsed_base)

            session_record = self._get_session_record(session_id)
            configuration = BenchmarkConfiguration.model_validate(
                json.loads(session_record.configuration_json)
            )
            self._call_guard.max_attempts = configuration.max_provider_attempts
            dataset = load_dataset(configuration.suite)
            document_ids = self._prepare_documents(dataset.cases)
            completed_pairs = {
                (result.case_id, result.pipeline)
                for result in self._load_result_records(session_id)
            }
            cancel_event = self._cancel_events[session_id]
            stop_status: BenchmarkSessionStatus | None = None
            max_seconds = configuration.max_execution_seconds

            for case in dataset.cases:
                for pipeline in _PIPELINES:
                    if (case.case_id, pipeline) in completed_pairs:
                        continue
                    if cancel_event.is_set():
                        stop_status = "cancelled"
                        break
                    if self._elapsed_session_seconds(session_id) >= max_seconds:
                        stop_status = "resource_limit"
                        break
                    consumed_calls = self._consumed_model_calls(session_id)
                    remaining_calls = configuration.max_model_calls - consumed_calls
                    if remaining_calls <= 0:
                        stop_status = "resource_limit"
                        break

                    reserved_calls = self._pair_call_reservation(
                        case=case,
                        pipeline=pipeline,
                        remaining_model_calls=remaining_calls,
                    )
                    self._reserve_pair(
                        session_id,
                        case.case_id,
                        pipeline,
                        reserved_calls,
                    )
                    result = await self._execute_pair(
                        session_id=session_id,
                        case=case,
                        pipeline=pipeline,
                        document_ids=document_ids,
                        remaining_model_calls=remaining_calls,
                        configuration=configuration,
                    )
                    self._persist_result(session_id, result)
                    await self._refresh_progress_and_aggregates(session_id)
                    if result["error_category"] == "rate_limited":
                        stop_status = "quota_exhausted"
                        break
                    if configuration.pacing_seconds:
                        try:
                            await asyncio.wait_for(
                                cancel_event.wait(),
                                timeout=configuration.pacing_seconds,
                            )
                        except TimeoutError:
                            pass
                        else:
                            stop_status = "cancelled"
                            break
                if stop_status is not None:
                    break

            if stop_status is None:
                remaining = self._load_result_records(session_id)
                stop_status = (
                    "completed"
                    if len(remaining) == len(dataset.cases) * len(_PIPELINES)
                    else "resource_limit"
                )
            self._finish_session(session_id, stop_status, None)
        except asyncio.CancelledError:
            self._finish_session(session_id, "cancelled", "Cancelled during application shutdown.")
            raise
        except Exception as exc:
            safe_message = sanitize_error_message(str(exc), max_length=500)
            self._finish_session(session_id, "failed", safe_message)
        finally:
            elapsed_ms = round((time.monotonic() - started_monotonic) * 1000, 2)
            with session_scope(self._session_factory) as session:
                row = session.get(BenchmarkSessionRecord, session_id)
                if row is not None and row.status == "running":
                    row.error_message = f"Runner stopped after {elapsed_ms:.2f}ms without final state."
                    row.status = "failed"
            self._execution_clock.pop(session_id, None)
            self._cancel_events.pop(session_id, None)
            self._tasks.pop(session_id, None)

    def _prepare_documents(self, cases: list[Any]) -> dict[str, str]:
        """Index synthetic documents once in the isolated benchmark database."""
        relative_paths = sorted({path for case in cases for path in case.documents})
        ids: dict[str, str] = {}
        for relative_path in relative_paths:
            asset_path = (_ASSET_ROOT / relative_path).resolve()
            if not asset_path.is_relative_to(_ASSET_ROOT.resolve()):
                raise ValueError("Benchmark document path escapes the checked-in assets directory.")
            raw = asset_path.read_bytes()
            with self._session_factory() as session:
                existing = session.execute(
                    select(DocumentRecord).where(
                        DocumentRecord.sha256_hash == hashlib.sha256(raw).hexdigest()
                    )
                ).scalar_one_or_none()
            if existing is None:
                record, _ = self._ingestion.ingest_bytes(
                    filename=asset_path.name,
                    content_type="text/plain",
                    raw_bytes=raw,
                )
                document_id = record.id
            else:
                document_id = existing.id
            ids[relative_path] = document_id
        return ids

    def _load_result_records(self, session_id: str) -> list[BenchmarkResultRecord]:
        with self._session_factory() as session:
            return list(
                session.execute(
                    select(BenchmarkResultRecord).where(
                        BenchmarkResultRecord.session_id == session_id
                    )
                ).scalars()
            )

    async def _execute_pair(
        self,
        *,
        session_id: str,
        case: Any,
        pipeline: BenchmarkPipeline,
        document_ids: dict[str, str],
        remaining_model_calls: int,
        configuration: BenchmarkConfiguration,
    ) -> dict[str, Any]:
        started = time.monotonic()
        remaining_duration = max(
            0.01,
            configuration.max_execution_seconds - self._elapsed_session_seconds(session_id),
        )
        execution_timeout = min(configuration.case_timeout_seconds, remaining_duration)
        answer: str | None = None
        error_category: str | None = None
        error_message: str | None = None
        status = "completed"
        model_provider: str | None = None
        model_id: str | None = None
        logical_model_calls: int | None = 0
        budget_model_calls = 0
        http_attempts: int | None = 0
        total_tokens: int | None = None
        input_tokens: int | None = None
        output_tokens: int | None = None
        thinking_tokens: int | None = None
        escalations: int | None = 0 if pipeline != "adaptive" else None
        cost_status = "not_applicable"
        actual_cost: float | None = None
        estimated_cost: float | None = None
        source_texts = [
            (_ASSET_ROOT / path).read_text(encoding="utf-8")
            for path in case.documents
        ]
        evidence = source_texts

        try:
            if case.category == "vision" and pipeline != "adaptive":
                status = "unsupported"
                error_category = "unsupported_modality"
                error_message = "Fixed text-only pipeline does not accept image inputs."
            elif case.category == "vision" and not self._adapter_registry.get_adapter("vision").is_configured():
                status = "unsupported"
                error_category = "unsupported_modality"
                error_message = "Adaptive vision slot is not configured; no substitute model was called."
            elif remaining_model_calls <= 0:
                status = "budget_exhausted"
                error_category = "model_call_budget"
                error_message = "Benchmark logical model-call budget exhausted."
            elif pipeline == "adaptive":
                image_base64 = None
                image_content_type = None
                if case.image:
                    image_path = (_ASSET_ROOT / case.image).resolve()
                    if not image_path.is_relative_to(_ASSET_ROOT.resolve()):
                        raise ValueError("Benchmark image path escapes the checked-in assets directory.")
                    image_base64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
                    image_content_type = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
                request = InferRequest(
                    query=case.query,
                    document_ids=[document_ids[path] for path in case.documents] or None,
                    image_base64=image_base64,
                    image_content_type=image_content_type,
                    optimization_preference=configuration.optimization_preference,
                    max_model_calls=min(20, remaining_model_calls),
                    max_execution_seconds=min(
                        configuration.case_timeout_seconds,
                        max(0.6, remaining_duration),
                    ),
                    max_token_budget=8000,
                    max_escalations=min(2, self._settings.neuroroute_max_escalations),
                    require_structured_output=case.category == "json",
                )
                response = await asyncio.wait_for(
                    self._orchestrator.run(request),
                    timeout=execution_timeout,
                )
                answer = response.final_answer
                status = "completed" if response.execution_status == "completed" else response.execution_status
                logical_model_calls = response.model_calls
                budget_model_calls = response.model_calls
                http_attempts = response.budget_usage.http_attempts
                input_tokens = response.prompt_tokens
                output_tokens = response.completion_tokens
                thinking_tokens = response.thinking_tokens
                total_tokens = response.total_tokens
                escalations = response.budget_usage.used_escalations
                if logical_model_calls == 0 and status == "completed":
                    cost_status = "not_applicable"
                    actual_cost = 0.0
                    estimated_cost = 0.0
                    input_tokens = 0
                    output_tokens = 0
                    thinking_tokens = 0
                    total_tokens = 0
                elif status != "completed":
                    cost_status = "unknown"
                    actual_cost = None
                    estimated_cost = None
                else:
                    cost_status = response.cost_status
                    actual_cost = response.actual_billed_cost_usd
                    estimated_cost = response.estimated_equivalent_cost_usd

                quota_warning = next(
                    (
                        warning for warning in response.warnings
                        if "429" in warning or "quota" in warning.lower()
                        or "rate limit" in warning.lower()
                    ),
                    None,
                )
                if quota_warning is not None or response.error_category == "rate_limited":
                    error_category = "rate_limited"
                    error_message = sanitize_error_message(
                        quota_warning or response.error_message or response.termination_reason,
                        max_length=500,
                    )
                elif status != "completed":
                    error_category = response.error_category or "execution_error"
                    error_message = sanitize_error_message(
                        response.error_message or response.termination_reason,
                        max_length=500,
                    )

                if response.workflow_graph.nodes:
                    def _slot_for_node(component_id: str) -> str | None:
                        if component_id.startswith("model."):
                            return component_id.removeprefix("model.")
                        if component_id == "tool.vision_handler":
                            return "vision"
                        return None

                    model_slots = list(
                        dict.fromkeys(
                            slot
                            for node in response.workflow_graph.nodes
                            if node.status == "completed"
                            and (slot := _slot_for_node(node.component_id)) is not None
                        )
                    )
                    if not model_slots:
                        model_slots = list(
                            dict.fromkeys(
                                slot
                                for node in response.workflow_graph.nodes
                                if node.status in {"failed", "timeout"}
                                and (slot := _slot_for_node(node.component_id)) is not None
                            )
                        )
                    if model_slots:
                        adapters = [
                            self._adapter_registry.get_adapter(slot)  # type: ignore[arg-type]
                            for slot in model_slots
                        ]
                        model_provider = ", ".join(dict.fromkeys(item.provider for item in adapters))
                        model_id = ", ".join(dict.fromkeys(item.model_id for item in adapters))
            else:
                slot = "lightweight" if pipeline == "fixed_lightweight" else "advanced"
                adapter = self._adapter_registry.get_adapter(slot)
                model_provider, model_id = adapter.provider, adapter.model_id
                source_block = (
                    "\n\nSynthetic benchmark source material:\n"
                    + "\n\n".join(source_texts)
                    if source_texts else ""
                )
                system_prompt = (
                    "Answer the user query using only available information. "
                    "For JSON requests, return only valid JSON with the requested structure."
                )
                prompt = case.query + source_block
                model_request = ModelRequest(
                    messages=[
                        ModelMessage(role="system", content=system_prompt),
                        ModelMessage(role="user", content=prompt),
                    ],
                    temperature=0.0,
                    max_tokens=512,
                    timeout_seconds=execution_timeout,
                )
                logical_model_calls = 1
                budget_model_calls = 1
                try:
                    model_response, http_attempts = await asyncio.wait_for(
                        self._call_guard.call_adapter(adapter, model_request),
                        timeout=execution_timeout,
                    )
                    answer = model_response.content
                    input_tokens = model_response.usage.prompt_tokens
                    output_tokens = model_response.usage.completion_tokens
                    thinking_tokens = model_response.usage.thinking_tokens
                    total_tokens = model_response.usage.total_tokens
                    actual_cost, estimated_cost, cost_status = resolve_usage_costs(
                        model_response.usage,
                        model_id=model_response.model_id,
                        is_model_call=True,
                        settings=self._settings,
                    )
                except AdapterError as exc:
                    status = "failed"
                    error_category = exc.error_category
                    error_message = sanitize_error_message(exc.message, max_length=500)
                    if exc.error_category in {"unconfigured", "invalid_input"}:
                        logical_model_calls = 0
                        budget_model_calls = 0
                    http_attempts = exc.attempts
                    cost_status = "unknown"
                except TimeoutError:
                    status = "failed"
                    error_category = "timeout"
                    error_message = "Benchmark case exceeded its configured duration limit."
                    http_attempts = None
                    cost_status = "unknown"
        except TimeoutError:
            status = "failed"
            error_category = "timeout"
            error_message = "Benchmark case exceeded its configured duration limit."
            logical_model_calls = None if pipeline == "adaptive" else logical_model_calls
            budget_model_calls = remaining_model_calls if pipeline == "adaptive" else budget_model_calls
            http_attempts = None
            cost_status = "unknown"
        except AdapterError as exc:
            status = "failed"
            error_category = exc.error_category
            error_message = sanitize_error_message(exc.message, max_length=500)
            logical_model_calls = 1 if pipeline != "adaptive" else None
            if pipeline != "adaptive" and exc.error_category in {"unconfigured", "invalid_input"}:
                logical_model_calls = 0
            budget_model_calls = (
                remaining_model_calls if pipeline == "adaptive" else logical_model_calls or 0
            )
            http_attempts = exc.attempts
            cost_status = "unknown"
        except Exception as exc:
            status = "failed"
            error_category = "execution_error"
            error_message = sanitize_error_message(str(exc), max_length=500)
            logical_model_calls = None if pipeline == "adaptive" else logical_model_calls
            budget_model_calls = remaining_model_calls if pipeline == "adaptive" else budget_model_calls
            cost_status = "unknown"

        latency_ms = round((time.monotonic() - started) * 1000, 2)
        grade = grade_case(
            case,
            answer,
            execution_status="completed" if status == "completed" else status,
            evidence=evidence,
        )
        return {
            "id": uuid4().hex,
            "case_id": case.case_id,
            "pipeline": pipeline,
            "category": case.category,
            "status": status,
            "answer": answer,
            "grade_json": grade.model_dump_json(),
            "model_provider": model_provider,
            "model_id": model_id,
            "logical_model_calls": logical_model_calls,
            "budget_model_calls": budget_model_calls,
            "http_attempts": http_attempts,
            "latency_ms": latency_ms,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "thinking_tokens": thinking_tokens,
            "total_tokens": total_tokens,
            "escalations": escalations,
            "cost_status": cost_status,
            "actual_billed_cost_usd": actual_cost,
            "estimated_equivalent_cost_usd": estimated_cost,
            "error_category": error_category,
            "error_message": error_message,
        }

    def _persist_result(self, session_id: str, values: dict[str, Any]) -> None:
        row = BenchmarkResultRecord(session_id=session_id, **values)
        with session_scope(self._session_factory) as session:
            duplicate = session.execute(
                select(BenchmarkResultRecord.id).where(
                    BenchmarkResultRecord.session_id == session_id,
                    BenchmarkResultRecord.case_id == values["case_id"],
                    BenchmarkResultRecord.pipeline == values["pipeline"],
                )
            ).first()
            if duplicate is not None:
                return
            session.add(row)
            session.flush()
            session_row = session.get(BenchmarkSessionRecord, session_id)
            if session_row is not None:
                session_row.elapsed_execution_ms = self._elapsed_session_seconds(session_id) * 1000
                session_row.current_case_id = None
                session_row.current_pipeline = None
                session_row.reserved_model_calls = 0
                session_row.progress_completed += 1

    async def _refresh_progress_and_aggregates(self, session_id: str) -> None:
        self._refresh_progress_and_aggregates_sync(session_id)

    def _refresh_progress_and_aggregates_sync(self, session_id: str) -> None:
        records = self._load_result_records(session_id)
        by_pipeline: dict[str, list[BenchmarkObservation]] = {key: [] for key in _PIPELINES}
        for record in records:
            grade_data = json.loads(record.grade_json)
            by_pipeline[record.pipeline].append(
                BenchmarkObservation(
                    case_id=record.case_id,
                    completed=record.status == "completed",
                    correct=bool(grade_data.get("passed", False)),
                    latency_ms=record.latency_ms,
                    model_calls=record.logical_model_calls,
                    total_tokens=record.total_tokens,
                    cost_status=record.cost_status,
                    actual_billed_cost_usd=record.actual_billed_cost_usd,
                    estimated_equivalent_cost_usd=record.estimated_equivalent_cost_usd,
                )
            )
        aggregates = {
            pipeline: summarize_observations(observations).model_dump(mode="json")
            for pipeline, observations in by_pipeline.items()
            if observations
        }
        with session_scope(self._session_factory) as session:
            row = session.get(BenchmarkSessionRecord, session_id)
            if row is not None:
                row.aggregates_json = json.dumps(aggregates, sort_keys=True)

    def _finish_session(
        self,
        session_id: str,
        status: BenchmarkSessionStatus,
        error_message: str | None,
    ) -> None:
        with session_scope(self._session_factory) as session:
            row = session.get(BenchmarkSessionRecord, session_id)
            if row is not None:
                row.status = status
                row.error_message = sanitize_error_message(error_message, max_length=500) if error_message else None
                row.completed_at = _utcnow()
                row.elapsed_execution_ms = self._elapsed_session_seconds(session_id) * 1000

    def export_json(self, session_id: str) -> dict[str, Any]:
        """Export persisted configuration, measured results, and available aggregates."""
        session = self.get_session(session_id)
        results = self.get_results(session_id)
        return {
            "session": session.model_dump(mode="json"),
            "results": [result.model_dump(mode="json") for result in results],
            "measurement_notice": (
                "Only values returned by configured pipelines are measured. Dry-run estimates "
                "are not execution results; missing telemetry remains null."
            ),
        }

    def export_csv(self, session_id: str) -> str:
        """Export one row per persisted case/pipeline pair using CSV standard encoding."""
        session = self.get_session(session_id)
        results = self.get_results(session_id)
        buffer = io.StringIO(newline="")
        fields = [
            "session_id",
            "dataset_id",
            "dataset_version",
            "suite",
            "case_id",
            "pipeline",
            "category",
            "status",
            "passed",
            "model_provider",
            "model_id",
            "logical_model_calls",
            "http_attempts",
            "latency_ms",
            "input_tokens",
            "output_tokens",
            "thinking_tokens",
            "total_tokens",
            "provider_total_tokens",
            "escalations",
            "cost_status",
            "actual_billed_cost_usd",
            "estimated_equivalent_cost_usd",
            "error_category",
            "error_message",
        ]
        writer = csv.DictWriter(buffer, fieldnames=fields)
        writer.writeheader()
        for result in results:
            values = result.model_dump(mode="json")
            row_values = {field: values.get(field) for field in fields}
            row_values.update(
                {
                    "session_id": session.session_id,
                    "dataset_id": session.dataset_id,
                    "dataset_version": session.dataset_version,
                    "suite": session.suite,
                    "passed": result.grade.get("passed"),
                }
            )
            writer.writerow(row_values)
        return buffer.getvalue()

    async def shutdown(self) -> None:
        """Request cancellation after current bounded operations and await active session tasks."""
        for event in self._cancel_events.values():
            event.set()
        tasks = [task for task in self._tasks.values() if not task.done()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
