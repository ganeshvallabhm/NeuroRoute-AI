"""Bounded, cohort-separated upgraded_v2 runner and quota-conscious live execution plans."""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime
import json
from pathlib import Path
import time
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field

from app.adapters.base import AdapterError, ModelMessage, ModelRequest
from app.adapters.registry import AdapterRegistry
from app.benchmark.v2 import (
    CATEGORY_EVALUATION_MODE,
    EvaluationMode,
    UpgradedBenchmarkCase,
    UpgradedBenchmarkMetrics,
    UpgradedCaseObservation,
    dry_run_v2_plan,
    grade_v2_case,
    load_v2_dataset,
    summarize_v2_observations,
)
from app.components.model_components import build_component_registry
from app.core.config import Settings
from app.db.database import create_db_engine, create_session_factory, init_db
from app.engine.dag import remaining_non_math_words
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.optimizer import RoutingOptimizer
from app.engine.orchestrator import AdaptiveInferenceOrchestrator
from app.schemas.infer import InferRequest, OptimizationPreference
from app.services.reliability import ModelCallGuard, sanitize_error_message
from app.services.telemetry import TelemetryService, resolve_usage_costs
from app.tools.ingestion import DocumentIngestionService

UpgradedPipelineName = Literal["fixed_lightweight", "fixed_advanced", "adaptive"]
UpgradedPlanId = Literal[
    "plan_a_minimal_smoke",
    "plan_b_matched_comparison",
    "plan_c_extended_sweep",
    "deterministic_subset",
    "custom_subset",
]

_V2_ROOT = Path(__file__).resolve().parents[2] / "benchmarks" / "v2"
DEFAULT_V2_EVIDENCE_PATH = _V2_ROOT / "results" / "latest_v2_evidence.json"
DEFAULT_SUBMISSION_DIR = Path(__file__).resolve().parents[3] / "SUBMISSION_PREPARATION"

_PLAN_A_LIVE_CASE_IDS = (
    "v2-fact-001",
    "v2-doc-001",
    "v2-miss-001",
    "v2-comp-001",
    "v2-json-001",
    "v2-vis-001",
    "v2-ambig-001",
)
_FAULT_INJECTION_EXCLUDED = ("v2-trunc-001", "v2-trunc-002")


class UpgradedLivePlanOption(BaseModel):
    """Quota-conscious live V2 evaluation proposal requiring explicit owner approval."""

    plan_id: UpgradedPlanId
    title: str
    recommended: bool
    hard_max_external_attempts: int
    estimated_external_attempts: int
    optimization_preference: OptimizationPreference
    pipelines: list[UpgradedPipelineName]
    deterministic_offline_cases: list[str]
    live_case_ids: list[str]
    excluded_fault_injection_cases: list[str]
    unsupported_cases: list[str]
    stop_on_429: bool = True
    cooldown_seconds: float
    rationale: str


class UpgradedLiveExecutionPlansResponse(BaseModel):
    """All three approval-gated live V2 evaluation proposals (zero external calls made)."""

    dataset_id: str
    version: str
    zero_live_calls_made: bool = True
    requires_explicit_owner_approval: bool = True
    exclusion_reason: str
    plans: list[UpgradedLivePlanOption]


class UpgradedRunRequest(BaseModel):
    """Request parameters for bounded upgraded_v2 execution."""

    mode: Literal["deterministic_only", "mocked_transport", "live_approved"] = "deterministic_only"
    owner_approved: bool = False
    plan_id: UpgradedPlanId = "deterministic_subset"
    pipelines: list[UpgradedPipelineName] = Field(default_factory=lambda: ["adaptive"], min_length=1)
    case_ids: list[str] | None = None
    optimization_preference: OptimizationPreference = "balanced"
    hard_max_external_calls: int = Field(default=0, ge=0, le=60)
    max_execution_seconds: float = Field(default=60.0, gt=1.0, le=300.0)
    cooldown_seconds: float = Field(default=0.0, ge=0.0, le=10.0)
    stop_on_429: bool = True
    persist_results: bool = False


class UpgradedCohortSummary(BaseModel):
    """Strictly isolated metrics summary for one evaluation mode cohort."""

    evaluation_mode: EvaluationMode
    case_ids: list[str]
    pipelines: dict[str, UpgradedBenchmarkMetrics]


class UpgradedRunResponse(BaseModel):
    """Bounded upgraded_v2 benchmark execution outcome with separated cohorts."""

    run_id: str
    created_at: str
    dataset_id: str
    version: str
    execution_mode: Literal["deterministic_only", "mocked_transport", "live_approved"]
    plan_id: UpgradedPlanId
    status: Literal["completed", "partial_budget_stopped", "halted_429_rate_limited"]
    halted_reason: str | None = None
    optimization_preference: OptimizationPreference
    hard_max_external_calls: int
    used_external_calls: int
    used_http_attempts: int
    elapsed_seconds: float
    total_pairs_planned: int
    total_pairs_executed: int
    production_db_mutated: bool = False
    historical_v1_sessions_preserved: bool = True
    cohorts: list[UpgradedCohortSummary]
    pipeline_metrics: dict[str, UpgradedBenchmarkMetrics]
    observations: list[UpgradedCaseObservation]


class UpgradedEvidenceStatusResponse(BaseModel):
    """Honest status payload for latest persisted V2 benchmark evidence."""

    status: Literal["available", "not_run_yet"]
    live_evaluation_pending: bool
    message: str
    evidence: UpgradedRunResponse | None = None


def _is_adaptive_zero_call(case: UpgradedBenchmarkCase) -> bool:
    if case.override_max_model_calls == 0:
        return True
    analysis = analyze_request_complexity(
        ComplexityAnalysisInput(
            query=case.query,
            has_image=bool(case.image),
            available_document_count=len(case.documents),
            require_structured_output=case.require_structured_output or None,
        )
    )
    return (
        "arithmetic_calculation" in analysis.detected_task_types
        and analysis.extracted_math_expression is not None
        and analysis.expression_coverage >= 0.75
        and len(
            remaining_non_math_words(
                analysis.query,
                analysis.extracted_math_expression,
                matched_span=analysis.matched_math_span,
            )
        )
        <= 2
        and not case.documents
        and not case.image
        and "multi_step_reasoning" not in analysis.detected_task_types
        and not analysis.structured_output_requested
    )


def _estimate_subset_calls(
    *,
    cases: list[UpgradedBenchmarkCase],
    pipelines: list[UpgradedPipelineName],
    adapter_registry: AdapterRegistry,
    optimization_preference: OptimizationPreference,
) -> tuple[int, list[str]]:
    statuses = {s.slot: s for s in adapter_registry.list_statuses()}
    unsupported: list[str] = []
    calls = 0
    for pipeline in pipelines:
        if pipeline in {"fixed_lightweight", "fixed_advanced"}:
            slot = "lightweight" if pipeline == "fixed_lightweight" else "advanced"
            configured = statuses[slot].configured
            for case in cases:
                if case.category == "vision_image_analysis":
                    unsupported.append(f"{pipeline}:{case.case_id}")
                    continue
                if case.override_max_model_calls == 0 or not configured:
                    continue
                calls += 1
        else:
            vision_ok = statuses["vision"].configured
            for case in cases:
                if case.category == "vision_image_analysis" and not vision_ok:
                    unsupported.append(f"adaptive:{case.case_id}")
                    continue
                if _is_adaptive_zero_call(case):
                    continue
                if optimization_preference == "reliability" and case.category != "vision_image_analysis":
                    calls += 2
                elif optimization_preference == "balanced" and case.category == "compound_multitool_reasoning":
                    calls += 2
                else:
                    calls += 1
    return calls, unsupported


def build_v2_live_execution_plans(
    *,
    adapter_registry: AdapterRegistry,
) -> UpgradedLiveExecutionPlansResponse:
    """Build Plan A (<=10), Plan B (<=30), and Plan C (<=60) without external requests."""
    dataset = load_v2_dataset()
    # Reuse dry_run_v2_plan to guarantee dataset consistency before building slices.
    dry_run_v2_plan(adapter_registry=adapter_registry, optimization_preference="balanced")

    by_id = {c.case_id: c for c in dataset.cases}
    det_ids = [c.case_id for c in dataset.cases if c.evaluation_mode == "deterministic_offline"]
    all_live_ids = [c.case_id for c in dataset.cases if c.evaluation_mode == "live_or_mocked"]

    plan_a_cases = [by_id[cid] for cid in [*det_ids, *_PLAN_A_LIVE_CASE_IDS]]
    plan_a_est, plan_a_unsup = _estimate_subset_calls(
        cases=plan_a_cases,
        pipelines=["adaptive"],
        adapter_registry=adapter_registry,
        optimization_preference="balanced",
    )

    plan_b_cases = [by_id[cid] for cid in [*det_ids, *_PLAN_A_LIVE_CASE_IDS]]
    plan_b_est, plan_b_unsup = _estimate_subset_calls(
        cases=plan_b_cases,
        pipelines=["fixed_advanced", "adaptive"],
        adapter_registry=adapter_registry,
        optimization_preference="balanced",
    )

    plan_c_cases = [by_id[cid] for cid in [*det_ids, *all_live_ids]]
    plan_c_est, plan_c_unsup = _estimate_subset_calls(
        cases=plan_c_cases,
        pipelines=["fixed_lightweight", "fixed_advanced", "adaptive"],
        adapter_registry=adapter_registry,
        optimization_preference="balanced",
    )

    return UpgradedLiveExecutionPlansResponse(
        dataset_id=dataset.dataset_id,
        version=dataset.version,
        zero_live_calls_made=True,
        requires_explicit_owner_approval=True,
        exclusion_reason=(
            "Cases v2-trunc-001 and v2-trunc-002 require deterministic MAX_TOKENS fault injection "
            "and are evaluated in the controlled fault-injection harness rather than live quota plans."
        ),
        plans=[
            UpgradedLivePlanOption(
                plan_id="plan_a_minimal_smoke",
                title="Plan A — Minimal Adaptive Smoke (<= 10 attempts)",
                recommended=True,
                hard_max_external_attempts=10,
                estimated_external_attempts=plan_a_est,
                optimization_preference="balanced",
                pipelines=["adaptive"],
                deterministic_offline_cases=det_ids,
                live_case_ids=list(_PLAN_A_LIVE_CASE_IDS),
                excluded_fault_injection_cases=list(_FAULT_INJECTION_EXCLUDED),
                unsupported_cases=plan_a_unsup,
                cooldown_seconds=1.5,
                rationale=(
                    "Runs adaptive orchestration across 6 deterministic zero-call cases plus 1 live "
                    "representative from every non-fault-injection category (~8 calls, hard cap 10)."
                ),
            ),
            UpgradedLivePlanOption(
                plan_id="plan_b_matched_comparison",
                title="Plan B — Matched Adaptive vs Fixed Advanced Comparison (<= 30 attempts)",
                recommended=False,
                hard_max_external_attempts=30,
                estimated_external_attempts=plan_b_est,
                optimization_preference="balanced",
                pipelines=["fixed_advanced", "adaptive"],
                deterministic_offline_cases=det_ids,
                live_case_ids=list(_PLAN_A_LIVE_CASE_IDS),
                excluded_fault_injection_cases=list(_FAULT_INJECTION_EXCLUDED),
                unsupported_cases=plan_b_unsup,
                cooldown_seconds=1.5,
                rationale=(
                    "Pairs adaptive vs fixed_advanced on the same 6 deterministic and 7 live cases "
                    "to measure live offload call savings and latency side-by-side (~18 calls, cap 30)."
                ),
            ),
            UpgradedLivePlanOption(
                plan_id="plan_c_extended_sweep",
                title="Plan C — Full 20-Case 3-Pipeline Non-Fault Sweep (<= 60 attempts)",
                recommended=False,
                hard_max_external_attempts=60,
                estimated_external_attempts=plan_c_est,
                optimization_preference="balanced",
                pipelines=["fixed_lightweight", "fixed_advanced", "adaptive"],
                deterministic_offline_cases=det_ids,
                live_case_ids=all_live_ids,
                excluded_fault_injection_cases=list(_FAULT_INJECTION_EXCLUDED),
                unsupported_cases=plan_c_unsup,
                cooldown_seconds=1.5,
                rationale=(
                    "Runs all 20 non-fault-injection cases across fixed_lightweight, fixed_advanced, "
                    "and adaptive pipelines (~48 calls, hard cap 60, immediate stop on HTTP 429)."
                ),
            ),
        ],
    )


def _select_cases(
    *,
    dataset_cases: list[UpgradedBenchmarkCase],
    request: UpgradedRunRequest,
) -> list[UpgradedBenchmarkCase]:
    by_id = {c.case_id: c for c in dataset_cases}
    if request.case_ids is not None:
        missing = [cid for cid in request.case_ids if cid not in by_id]
        if missing:
            raise ValueError(f"Unknown upgraded_v2 case_ids: {missing}")
        selected = [by_id[cid] for cid in request.case_ids]
    elif request.mode == "deterministic_only" or request.plan_id == "deterministic_subset":
        selected = [c for c in dataset_cases if c.evaluation_mode == "deterministic_offline"]
    elif request.plan_id in {"plan_a_minimal_smoke", "plan_b_matched_comparison"}:
        allowed = set(
            c.case_id for c in dataset_cases if c.evaluation_mode == "deterministic_offline"
        ) | set(_PLAN_A_LIVE_CASE_IDS)
        selected = [c for c in dataset_cases if c.case_id in allowed]
    elif request.plan_id == "plan_c_extended_sweep":
        selected = [c for c in dataset_cases if c.evaluation_mode != "mocked_fault_injection"]
    else:
        selected = list(dataset_cases)

    if request.mode == "deterministic_only":
        non_det = [c.case_id for c in selected if c.evaluation_mode != "deterministic_offline"]
        if non_det:
            raise ValueError(
                f"deterministic_only mode permits only deterministic_offline cases; disallowed: {non_det}"
            )
    return selected


def _resolve_plan_cap(request: UpgradedRunRequest) -> int:
    if request.mode == "deterministic_only":
        return 0
    plan_caps = {
        "plan_a_minimal_smoke": 10,
        "plan_b_matched_comparison": 30,
        "plan_c_extended_sweep": 60,
        "deterministic_subset": 0,
        "custom_subset": 60,
    }
    cap = request.hard_max_external_calls
    if request.mode == "live_approved":
        if cap <= 0:
            raise ValueError("live_approved execution requires hard_max_external_calls >= 1.")
        max_allowed = plan_caps[request.plan_id]
        if cap > max_allowed:
            raise ValueError(
                f"hard_max_external_calls ({cap}) exceeds maximum permitted for {request.plan_id} ({max_allowed})."
            )
    return cap


async def _execute_fixed_case(
    *,
    case: UpgradedBenchmarkCase,
    pipeline: Literal["fixed_lightweight", "fixed_advanced"],
    adapter_registry: AdapterRegistry,
    call_guard: ModelCallGuard,
    settings: Settings,
    source_texts: list[str],
    remaining_external_budget: int,
    case_timeout_seconds: float,
) -> tuple[UpgradedCaseObservation, int, int, bool]:
    slot = "lightweight" if pipeline == "fixed_lightweight" else "advanced"
    mode = case.evaluation_mode or CATEGORY_EVALUATION_MODE[case.category]
    started = time.monotonic()

    if case.image:
        return (
            UpgradedCaseObservation(
                case_id=case.case_id,
                category=case.category,
                evaluation_mode=mode,
                pipeline=pipeline,
                execution_status="unsupported",
                answer=None,
                correct=False,
                should_offload_to_calculator=bool(case.expected_offload),
                unsupported=True,
                latency_ms=round((time.monotonic() - started) * 1000, 2),
                model_calls=0,
                cost_status="not_applicable",
            ),
            0,
            0,
            False,
        )

    if case.override_max_model_calls == 0 or remaining_external_budget <= 0:
        return (
            UpgradedCaseObservation(
                case_id=case.case_id,
                category=case.category,
                evaluation_mode=mode,
                pipeline=pipeline,
                execution_status="budget_exhausted",
                answer=None,
                correct=grade_v2_case(
                    case,
                    execution_status="budget_exhausted",
                    answer=None,
                    evidence=source_texts,
                ),
                should_offload_to_calculator=bool(case.expected_offload),
                latency_ms=round((time.monotonic() - started) * 1000, 2),
                model_calls=0,
                cost_status="not_applicable",
            ),
            0,
            0,
            False,
        )

    adapter = adapter_registry.get_adapter(slot)
    source_block = (
        "\n\nSynthetic benchmark source material:\n" + "\n\n".join(source_texts)
        if source_texts
        else ""
    )
    model_req = ModelRequest(
        messages=[
            ModelMessage(
                role="system",
                content=(
                    "Answer the user query using only available information. "
                    "For JSON requests, return only valid JSON with the requested structure."
                ),
            ),
            ModelMessage(role="user", content=case.query + source_block),
        ],
        temperature=0.0,
        max_tokens=512,
        timeout_seconds=case_timeout_seconds,
    )
    logical_calls = 1
    http_attempts = 1
    rate_limited = False
    exec_status = "completed"
    answer: str | None = None
    p_tok: int | None = None
    c_tok: int | None = None
    t_tok: int | None = None
    tot_tok: int | None = None
    cost_status = "unknown"
    actual_cost: float | None = None
    est_cost: float | None = None

    try:
        resp, attempts = await asyncio.wait_for(
            call_guard.call_adapter(adapter, model_req),
            timeout=case_timeout_seconds,
        )
        http_attempts = attempts or 1
        answer = resp.content
        p_tok = resp.usage.prompt_tokens
        c_tok = resp.usage.completion_tokens
        t_tok = resp.usage.thinking_tokens
        tot_tok = resp.usage.total_tokens
        actual_cost, est_cost, cost_status = resolve_usage_costs(
            resp.usage,
            model_id=resp.model_id,
            is_model_call=True,
            settings=settings,
        )
    except AdapterError as exc:
        exec_status = "failed"
        http_attempts = exc.attempts or (0 if exc.error_category == "unconfigured" else 1)
        if exc.error_category in {"unconfigured", "invalid_input"}:
            logical_calls = 0
        if exc.error_category == "rate_limited" or exc.status_code == 429:
            rate_limited = True
        sanitize_error_message(exc.message)
    except TimeoutError:
        exec_status = "failed"
        http_attempts = 1

    obs = UpgradedCaseObservation(
        case_id=case.case_id,
        category=case.category,
        evaluation_mode=mode,
        pipeline=pipeline,
        execution_status=exec_status,
        answer=answer,
        correct=grade_v2_case(
            case,
            execution_status=exec_status,
            answer=answer,
            evidence=source_texts,
            offloaded_to_calculator=False,
        ),
        offloaded_to_calculator=False,
        should_offload_to_calculator=bool(case.expected_offload),
        outage=exec_status == "failed",
        latency_ms=round((time.monotonic() - started) * 1000, 2),
        model_calls=logical_calls,
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
        thinking_tokens=t_tok,
        total_tokens=tot_tok,
        cost_status=cost_status,
        estimated_equivalent_cost_usd=est_cost,
        actual_billed_cost_usd=actual_cost,
    )
    return obs, logical_calls, http_attempts, rate_limited


async def run_v2_bounded_benchmark(
    *,
    request: UpgradedRunRequest,
    adapter_registry: AdapterRegistry,
    settings: Settings,
    evidence_path: Path | None = None,
) -> UpgradedRunResponse:
    """Execute upgraded_v2 strictly within hard call caps, mode isolation, and 429 aborts."""
    if request.mode == "live_approved" and not request.owner_approved:
        raise ValueError("Explicit owner_approved=True is required for live_approved execution.")

    dataset = load_v2_dataset()
    selected_cases = _select_cases(dataset_cases=dataset.cases, request=request)
    hard_cap = _resolve_plan_cap(request)

    ephemeral_engine = create_db_engine("sqlite:///:memory:")
    init_db(ephemeral_engine)
    ephemeral_session_factory = create_session_factory(ephemeral_engine)
    telemetry = TelemetryService(ephemeral_session_factory, settings)
    ingestion = DocumentIngestionService(ephemeral_session_factory, settings)
    call_guard = ModelCallGuard(settings, max_attempts=1)
    registry = build_component_registry(
        settings=settings,
        session_factory=ephemeral_session_factory,
        adapter_registry=adapter_registry,
        call_guard=call_guard,
        ingestion_service=ingestion,
    )
    optimizer = RoutingOptimizer(session_factory=ephemeral_session_factory)
    orchestrator = AdaptiveInferenceOrchestrator(
        settings=settings,
        session_factory=ephemeral_session_factory,
        registry=registry,
        telemetry=telemetry,
        ingestion=ingestion,
        optimizer=optimizer,
    )

    doc_ids: dict[str, str] = {}
    doc_texts: dict[str, str] = {}
    observations: list[UpgradedCaseObservation] = []
    used_external_calls = 0
    used_http_attempts = 0
    run_status: Literal["completed", "partial_budget_stopped", "halted_429_rate_limited"] = "completed"
    halted_reason: str | None = None
    started_run = time.monotonic()

    try:
        for case in selected_cases:
            for rel in case.documents:
                if rel not in doc_ids:
                    resolved = (_V2_ROOT / rel).resolve()
                    raw = resolved.read_bytes()
                    record, _ = ingestion.ingest_bytes(
                        filename=resolved.name,
                        content_type="text/plain",
                        raw_bytes=raw,
                    )
                    doc_ids[rel] = record.id
                    doc_texts[rel] = raw.decode("utf-8")

        for pipeline in request.pipelines:
            for case in selected_cases:
                elapsed = time.monotonic() - started_run
                if elapsed >= request.max_execution_seconds:
                    run_status = "partial_budget_stopped"
                    halted_reason = "max_execution_seconds_reached"
                    break

                remaining_calls = max(0, hard_cap - max(used_external_calls, used_http_attempts))
                is_det_zero = pipeline == "adaptive" and _is_adaptive_zero_call(case)
                needs_model = (
                    (pipeline != "adaptive" and not case.image and case.override_max_model_calls != 0)
                    or (pipeline == "adaptive" and not is_det_zero)
                )
                if needs_model and remaining_calls <= 0:
                    run_status = "partial_budget_stopped"
                    halted_reason = "hard_max_external_calls_reached"
                    break

                source_texts = [doc_texts[rel] for rel in case.documents]
                mode = case.evaluation_mode or CATEGORY_EVALUATION_MODE[case.category]
                fatal_stop_reason: str | None = None

                if pipeline != "adaptive":
                    obs, calls_used, attempts_used, rate_limited = await _execute_fixed_case(
                        case=case,
                        pipeline=pipeline,
                        adapter_registry=adapter_registry,
                        call_guard=call_guard,
                        settings=settings,
                        source_texts=source_texts,
                        remaining_external_budget=remaining_calls,
                        case_timeout_seconds=min(30.0, max(1.0, request.max_execution_seconds - elapsed)),
                    )
                    if rate_limited:
                        fatal_stop_reason = "rate_limited_429"
                else:
                    image_b64: str | None = None
                    image_ct: str | None = None
                    if case.image:
                        img_path = (_V2_ROOT / case.image).resolve()
                        image_b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                        image_ct = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"

                    case_call_cap = (
                        case.override_max_model_calls
                        if case.override_max_model_calls is not None
                        else min(3, remaining_calls)
                    )
                    res = await orchestrator.run(
                        InferRequest(
                            query=case.query,
                            document_ids=[doc_ids[r] for r in case.documents] or None,
                            image_base64=image_b64,
                            image_content_type=image_ct,
                            optimization_preference=request.optimization_preference,
                            max_model_calls=case_call_cap,
                            max_execution_seconds=min(30.0, max(1.0, request.max_execution_seconds - elapsed)),
                            max_escalations=min(2, settings.neuroroute_max_escalations),
                            require_structured_output=case.require_structured_output or None,
                        )
                    )
                    nodes = res.workflow_graph.nodes
                    offloaded = res.model_calls == 0 and any(
                        n.component_id == "tool.calculator" and n.status == "completed"
                        for n in nodes
                    )
                    trunc_occurred = (
                        any(ev.failure_category == "truncated_response" for ev in res.escalation_events)
                        or res.error_category == "truncated_response"
                    )
                    trunc_recovered = trunc_occurred and res.execution_status == "completed"
                    evidence = [c.excerpt for c in res.evidence_citations]
                    rate_limited = res.error_category == "rate_limited" or any(
                        "429" in w or "rate limit" in w.lower() or "quota" in w.lower()
                        for w in res.warnings
                    )
                    if rate_limited:
                        fatal_stop_reason = "rate_limited_429"
                    elif res.error_category == "auth_error":
                        fatal_stop_reason = "auth_error"
                    elif res.error_category in {"unreachable", "model_unavailable"}:
                        fatal_stop_reason = "provider_unavailable"
                    calls_used = res.model_calls
                    attempts_used = res.budget_usage.http_attempts
                    obs = UpgradedCaseObservation(
                        case_id=case.case_id,
                        category=case.category,
                        evaluation_mode=mode,
                        pipeline="adaptive",
                        execution_status=res.execution_status,
                        answer=res.final_answer,
                        correct=grade_v2_case(
                            case,
                            execution_status=res.execution_status,
                            answer=res.final_answer,
                            evidence=evidence,
                            offloaded_to_calculator=offloaded,
                        ),
                        offloaded_to_calculator=offloaded,
                        should_offload_to_calculator=bool(case.expected_offload),
                        truncation_occurred=trunc_occurred,
                        truncation_recovered=trunc_recovered,
                        unsupported=res.error_category == "unsupported_modality",
                        outage=res.execution_status == "failed" and res.error_category != "unsupported_modality",
                        latency_ms=res.total_latency_ms,
                        model_calls=res.model_calls,
                        prompt_tokens=res.prompt_tokens,
                        completion_tokens=res.completion_tokens,
                        thinking_tokens=res.thinking_tokens,
                        total_tokens=res.total_tokens,
                        cost_status=res.cost_status,
                        estimated_equivalent_cost_usd=res.estimated_equivalent_cost_usd,
                        actual_billed_cost_usd=res.actual_billed_cost_usd,
                    )

                observations.append(obs)
                used_external_calls += calls_used
                used_http_attempts += attempts_used

                if fatal_stop_reason == "rate_limited_429" and request.stop_on_429:
                    run_status = "halted_429_rate_limited"
                    halted_reason = "rate_limited_429"
                    break
                if fatal_stop_reason in {"auth_error", "provider_unavailable"}:
                    run_status = "partial_budget_stopped"
                    halted_reason = fatal_stop_reason
                    break

                if attempts_used > 0 and request.cooldown_seconds > 0:
                    await asyncio.sleep(request.cooldown_seconds)

            if run_status != "completed":
                break
    finally:
        ephemeral_engine.dispose()

    fixed_adv_obs = [o for o in observations if o.pipeline == "fixed_advanced"]
    fixed_adv_calls = (
        sum(o.model_calls or 0 for o in fixed_adv_obs)
        if fixed_adv_obs and all(o.model_calls is not None for o in fixed_adv_obs)
        else None
    )

    pipeline_metrics: dict[str, UpgradedBenchmarkMetrics] = {}
    for p_name in request.pipelines:
        p_obs = [o for o in observations if o.pipeline == p_name]
        if p_obs:
            pipeline_metrics[p_name] = summarize_v2_observations(
                pipeline=p_name,
                observations=p_obs,
                fixed_advanced_model_calls=fixed_adv_calls,
            )

    cohorts: list[UpgradedCohortSummary] = []
    for mode_name in ("deterministic_offline", "mocked_fault_injection", "live_or_mocked"):
        mode_obs = [o for o in observations if o.evaluation_mode == mode_name]
        if not mode_obs:
            continue
        mode_cases = list(dict.fromkeys(o.case_id for o in mode_obs))
        mode_adv_obs = [o for o in mode_obs if o.pipeline == "fixed_advanced"]
        mode_adv_calls = (
            sum(o.model_calls or 0 for o in mode_adv_obs)
            if mode_adv_obs and all(o.model_calls is not None for o in mode_adv_obs)
            else None
        )
        cohorts.append(
            UpgradedCohortSummary(
                evaluation_mode=mode_name,
                case_ids=mode_cases,
                pipelines={
                    p_name: summarize_v2_observations(
                        pipeline=p_name,
                        observations=[o for o in mode_obs if o.pipeline == p_name],
                        fixed_advanced_model_calls=mode_adv_calls,
                    )
                    for p_name in request.pipelines
                    if any(o.pipeline == p_name for o in mode_obs)
                },
            )
        )

    result = UpgradedRunResponse(
        run_id=f"v2run-{uuid.uuid4().hex[:12]}",
        created_at=datetime.now(UTC).isoformat(),
        dataset_id=dataset.dataset_id,
        version=dataset.version,
        execution_mode=request.mode,
        plan_id=request.plan_id,
        status=run_status,
        halted_reason=halted_reason,
        optimization_preference=request.optimization_preference,
        hard_max_external_calls=hard_cap,
        used_external_calls=used_external_calls,
        used_http_attempts=used_http_attempts,
        elapsed_seconds=round(time.monotonic() - started_run, 3),
        total_pairs_planned=len(selected_cases) * len(request.pipelines),
        total_pairs_executed=len(observations),
        cohorts=cohorts,
        pipeline_metrics=pipeline_metrics,
        observations=observations,
    )

    if request.persist_results or evidence_path is not None:
        target = evidence_path or DEFAULT_V2_EVIDENCE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    return result


def load_latest_v2_evidence(
    evidence_path: Path | None = None,
) -> UpgradedEvidenceStatusResponse:
    """Read the latest persisted V2 benchmark evidence or return honest pending status."""
    target = evidence_path or DEFAULT_V2_EVIDENCE_PATH
    if not target.is_file():
        return UpgradedEvidenceStatusResponse(
            status="not_run_yet",
            live_evaluation_pending=True,
            message=(
                "No persisted live V2 benchmark run exists yet. Offline deterministic, "
                "mocked fault-injection, and simulated optimizer evaluations are reported separately."
            ),
            evidence=None,
        )
    data = json.loads(target.read_text(encoding="utf-8"))
    evidence = UpgradedRunResponse.model_validate(data)
    return UpgradedEvidenceStatusResponse(
        status="available",
        live_evaluation_pending=evidence.execution_mode != "live_approved",
        message=f"Loaded persisted V2 evidence ({evidence.execution_mode}, status={evidence.status}).",
        evidence=evidence,
    )


class Phase11OfflineSummary(BaseModel):
    """Read-only summary of the 48-case offline NL/symbolic arithmetic artifact."""

    status: Literal["available", "unavailable"]
    evidence_type: str | None = None
    external_api_calls_made: int | None = None
    case_count: int | None = None
    additional_cases_offloaded_at_zero_model_calls: int | None = None
    baseline_v1_1_0: dict[str, Any] | None = None
    upgraded_phase_11: dict[str, Any] | None = None


class Phase11FailureScenarioDelta(BaseModel):
    """Per-scenario comparison between frozen v1.1.0 and Phase 11 recovery."""

    scenario_id: str
    name: str
    expected_failure_category: str
    baseline_status: str | None = None
    upgraded_status: str | None = None
    baseline_escalations: int | None = None
    upgraded_escalations: int | None = None
    upgraded_reused_tool_outputs: list[str] = Field(default_factory=list)
    unique_provider_configs_upgraded: bool | None = None
    budget_compliance: bool | None = None
    incomplete_never_verified: bool | None = None


class Phase11FailureRecoverySummary(BaseModel):
    """Read-only summary of the 12-scenario controlled fault-injection artifact."""

    status: Literal["available", "unavailable"]
    evidence_type: str | None = None
    external_api_calls_made: int | None = None
    scenario_count: int | None = None
    baseline_v1_1_0: dict[str, Any] | None = None
    upgraded_phase_11: dict[str, Any] | None = None
    scenario_deltas: list[Phase11FailureScenarioDelta] = Field(default_factory=list)


class Phase11FeedbackSummary(BaseModel):
    """Read-only summary of simulated optimizer lifecycle & threshold sensitivity."""

    status: Literal["available", "unavailable"]
    evidence_type: str | None = None
    is_simulated: bool = True
    external_api_calls_made: int | None = None
    production_db_check: dict[str, Any] | None = None
    current_thresholds: dict[str, Any] | None = None
    scenarios: list[dict[str, Any]] = Field(default_factory=list)
    sensitivity_sweep: list[dict[str, Any]] = Field(default_factory=list)
    threshold_assessment: str | None = None


class Phase11EvidenceBundle(BaseModel):
    """Strict provenance-separated bundle of Phase 11 evidence artifacts."""

    offline_arithmetic: Phase11OfflineSummary
    failure_recovery: Phase11FailureRecoverySummary
    feedback_optimizer: Phase11FeedbackSummary
    v2_live_evidence: UpgradedEvidenceStatusResponse


def _read_json_if_present(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError):
        return None


def load_phase11_evidence_bundle(
    *,
    submission_dir: Path | None = None,
    v2_evidence_path: Path | None = None,
) -> Phase11EvidenceBundle:
    """Load persisted Phase 11 evaluation JSONs honestly without fabricating missing values."""
    root = submission_dir or DEFAULT_SUBMISSION_DIR

    offline_raw = _read_json_if_present(root / "OFFLINE_EVALUATION_RESULTS.json")
    if offline_raw is None:
        offline = Phase11OfflineSummary(status="unavailable")
    else:
        delta = offline_raw.get("comparative_delta") or {}
        offline = Phase11OfflineSummary(
            status="available",
            evidence_type=offline_raw.get("evidence_type"),
            external_api_calls_made=offline_raw.get("external_api_calls_made"),
            case_count=offline_raw.get("case_count"),
            additional_cases_offloaded_at_zero_model_calls=delta.get(
                "additional_cases_offloaded_at_zero_model_calls"
            ),
            baseline_v1_1_0=offline_raw.get("baseline_v1_1_0"),
            upgraded_phase_11=offline_raw.get("upgraded_phase_11"),
        )

    fr_raw = _read_json_if_present(root / "FAILURE_RECOVERY_RESULTS.json")
    if fr_raw is None:
        failure = Phase11FailureRecoverySummary(status="unavailable")
    else:
        base_by_id = {
            row["scenario_id"]: row
            for row in fr_raw.get("baseline_scenarios") or []
            if isinstance(row, dict) and "scenario_id" in row
        }
        up_rows = [
            row for row in fr_raw.get("upgraded_scenarios") or [] if isinstance(row, dict)
        ]
        deltas = []
        for up in up_rows:
            sid = str(up.get("scenario_id", ""))
            base = base_by_id.get(sid, {})
            deltas.append(
                Phase11FailureScenarioDelta(
                    scenario_id=sid,
                    name=str(up.get("name", sid)),
                    expected_failure_category=str(up.get("expected_failure_category", "")),
                    baseline_status=base.get("final_execution_status"),
                    upgraded_status=up.get("final_execution_status"),
                    baseline_escalations=base.get("used_escalations"),
                    upgraded_escalations=up.get("used_escalations"),
                    upgraded_reused_tool_outputs=list(up.get("reused_tool_outputs") or []),
                    unique_provider_configs_upgraded=up.get("unique_provider_configs"),
                    budget_compliance=up.get("budget_compliance"),
                    incomplete_never_verified=up.get("incomplete_never_verified"),
                )
            )
        failure = Phase11FailureRecoverySummary(
            status="available",
            evidence_type=fr_raw.get("evidence_type"),
            external_api_calls_made=fr_raw.get("external_api_calls_made"),
            scenario_count=fr_raw.get("scenario_count"),
            baseline_v1_1_0=fr_raw.get("baseline_v1_1_0"),
            upgraded_phase_11=fr_raw.get("upgraded_phase_11"),
            scenario_deltas=deltas,
        )

    fb_raw = _read_json_if_present(root / "FEEDBACK_POLICY_EVALUATION.json")
    if fb_raw is None:
        feedback = Phase11FeedbackSummary(status="unavailable")
    else:
        compact_scenarios = [
            {
                "scenario": s.get("scenario"),
                "selected": s.get("selected"),
                "expected": s.get("expected"),
                "passed": s.get("passed"),
                "policy_flips": s.get("policy_flips"),
                "reason": s.get("reason") or (
                    f"policy_flips={s.get('policy_flips')}" if "policy_flips" in s else ""
                ),
            }
            for s in fb_raw.get("scenarios") or []
            if isinstance(s, dict)
        ]
        sweep_summary = [
            {
                "correctness_floor": item.get("correctness_floor"),
                "mediocre_60pct_vs_unmeasured": (
                    (item.get("cases") or {}).get("mediocre_60pct_challenger_vs_unmeasured_default") or {}
                ).get("selected"),
                "prevented_weak_promotion": (
                    (item.get("cases") or {}).get("mediocre_60pct_challenger_vs_unmeasured_default") or {}
                ).get("prevented_weak_promotion"),
                "adapted_from_20pct_failing": (
                    (item.get("cases") or {}).get("60pct_challenger_vs_20pct_degraded_default") or {}
                ).get("adapted_from_failing_default"),
            }
            for item in fb_raw.get("correctness_floor_sensitivity_analysis") or []
            if isinstance(item, dict)
        ]
        feedback = Phase11FeedbackSummary(
            status="available",
            evidence_type=fb_raw.get("evidence_type"),
            is_simulated=bool(fb_raw.get("is_simulated", True)),
            external_api_calls_made=fb_raw.get("external_api_calls_made"),
            production_db_check=fb_raw.get("production_db_check"),
            current_thresholds=fb_raw.get("current_thresholds"),
            scenarios=compact_scenarios,
            sensitivity_sweep=sweep_summary,
            threshold_assessment=fb_raw.get("threshold_assessment"),
        )

    return Phase11EvidenceBundle(
        offline_arithmetic=offline,
        failure_recovery=failure,
        feedback_optimizer=feedback,
        v2_live_evidence=load_latest_v2_evidence(evidence_path=v2_evidence_path),
    )
