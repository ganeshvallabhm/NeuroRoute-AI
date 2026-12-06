"""Upgraded v2 evaluation suite (11 categories, 11 metrics, provider-free dry-run budget)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import statistics
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.adapters.registry import AdapterRegistry
from app.benchmark.evaluator import _answer_matches, _contains_number, _contains_phrase, _percentile_nearest_rank
from app.engine.dag import remaining_non_math_words
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity

UpgradedCategory = Literal[
    "deterministic_symbolic_math",
    "deterministic_nl_arithmetic",
    "simple_factual_qa",
    "document_grounded_qa",
    "missing_evidence_abstention",
    "compound_multitool_reasoning",
    "strict_json_output",
    "truncation_recovery_budget",
    "vision_image_analysis",
    "error_budget_exhaustion",
    "ambiguous_prompt_rejection",
]

UPGRADED_V2_CATEGORIES: tuple[UpgradedCategory, ...] = (
    "deterministic_symbolic_math",
    "deterministic_nl_arithmetic",
    "simple_factual_qa",
    "document_grounded_qa",
    "missing_evidence_abstention",
    "compound_multitool_reasoning",
    "strict_json_output",
    "truncation_recovery_budget",
    "vision_image_analysis",
    "error_budget_exhaustion",
    "ambiguous_prompt_rejection",
)

EvaluationMode = Literal["deterministic_offline", "mocked_fault_injection", "live_or_mocked"]

CATEGORY_EVALUATION_MODE: dict[UpgradedCategory, EvaluationMode] = {
    "deterministic_symbolic_math": "deterministic_offline",
    "deterministic_nl_arithmetic": "deterministic_offline",
    "error_budget_exhaustion": "deterministic_offline",
    "truncation_recovery_budget": "mocked_fault_injection",
    "simple_factual_qa": "live_or_mocked",
    "document_grounded_qa": "live_or_mocked",
    "missing_evidence_abstention": "live_or_mocked",
    "compound_multitool_reasoning": "live_or_mocked",
    "strict_json_output": "live_or_mocked",
    "vision_image_analysis": "live_or_mocked",
    "ambiguous_prompt_rejection": "live_or_mocked",
}

_V2_PATH = Path(__file__).resolve().parents[2] / "benchmarks" / "v2" / "upgraded_v2.json"


class UpgradedBenchmarkCase(BaseModel):
    """Single objective evaluation case in the upgraded v2 suite."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    category: UpgradedCategory
    query: str = Field(min_length=1)
    accepted_answers: list[str] = Field(default_factory=list)
    numeric_answer: str | None = None
    required_answer_phrases: list[str] = Field(default_factory=list)
    evidence_phrases: list[str] = Field(default_factory=list)
    expected_json: dict[str, Any] | list[Any] | None = None
    documents: list[str] = Field(default_factory=list)
    image: str | None = None
    expected_offload: bool | None = None
    expect_abstention: bool = False
    require_structured_output: bool = False
    expect_truncation_recovery: bool = False
    override_max_model_calls: int | None = Field(default=None, ge=0, le=20)
    expect_status: str | None = None
    evaluation_mode: EvaluationMode | None = None

    @model_validator(mode="after")
    def validate_case(self) -> UpgradedBenchmarkCase:
        expected_mode = CATEGORY_EVALUATION_MODE[self.category]
        if self.evaluation_mode is None:
            self.evaluation_mode = expected_mode
        elif self.evaluation_mode != expected_mode:
            raise ValueError(
                f"evaluation_mode '{self.evaluation_mode}' does not match category '{self.category}' ({expected_mode})"
            )
        if self.numeric_answer is not None:
            try:
                num = Decimal(self.numeric_answer.replace(",", ""))
            except InvalidOperation as exc:
                raise ValueError("numeric_answer must parse cleanly as Decimal") from exc
            if not num.is_finite():
                raise ValueError("numeric_answer must be finite")
        if self.category in {"document_grounded_qa", "missing_evidence_abstention"} and not self.documents:
            raise ValueError(f"{self.category} requires documents")
        if self.category == "vision_image_analysis" and not self.image:
            raise ValueError("vision_image_analysis requires image asset")
        if self.category == "strict_json_output" and self.expected_json is None:
            raise ValueError("strict_json_output requires expected_json")
        return self


class UpgradedBenchmarkDataset(BaseModel):
    """Validated upgraded_v2 dataset preserving full local asset containment."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    suite: Literal["upgraded_v2"] = "upgraded_v2"
    cases: list[UpgradedBenchmarkCase] = Field(min_length=11)

    @model_validator(mode="after")
    def validate_distribution(self) -> UpgradedBenchmarkDataset:
        ids = [c.case_id for c in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate case_id values in upgraded_v2")
        counts = Counter(c.category for c in self.cases)
        missing = [cat for cat in UPGRADED_V2_CATEGORIES if counts.get(cat, 0) < 1]
        if missing:
            raise ValueError(f"upgraded_v2 missing required categories: {missing}")
        return self


class UpgradedDatasetSummary(BaseModel):
    """Public dataset metadata summary for v2 without exposing answer keys."""

    dataset_id: str
    version: str
    suite: Literal["upgraded_v2"] = "upgraded_v2"
    case_count: int
    category_counts: dict[str, int]
    evaluation_mode_counts: dict[str, int]
    category_evaluation_modes: dict[str, EvaluationMode]
    preserves_v1_suites: bool = True


class UpgradedPipelineBudgetProposal(BaseModel):
    """Exact provider-free dry-run call estimate for one pipeline across v2."""

    pipeline: Literal["fixed_lightweight", "fixed_advanced", "adaptive"]
    estimated_model_calls: int
    deterministic_zero_call_cases: int
    unsupported_cases: list[str]
    model_provider: str | None
    model_id: str | None
    model_configured: bool | None


class UpgradedDryRunResponse(BaseModel):
    """Provider-free call budget proposal and category audit for upgraded_v2."""

    dataset_id: str
    version: str
    suite: Literal["upgraded_v2"] = "upgraded_v2"
    case_count: int
    execution_pairs: int
    optimization_preference: Literal["speed", "balanced", "cost_efficiency", "reliability"]
    estimated_total_model_calls: int
    estimated_adaptive_calls_saved_vs_fixed_advanced: int
    estimated_text_subset_calls_saved_vs_fixed_advanced: int
    pipelines: list[UpgradedPipelineBudgetProposal]
    no_provider_requests_made: bool = True
    methodology_note: str


class UpgradedCaseObservation(BaseModel):
    """Observed evaluation record for one v2 case execution."""

    case_id: str
    category: UpgradedCategory
    evaluation_mode: EvaluationMode | None = None
    pipeline: Literal["fixed_lightweight", "fixed_advanced", "adaptive"]
    execution_status: str
    answer: str | None
    correct: bool
    offloaded_to_calculator: bool = False
    should_offload_to_calculator: bool = False
    truncation_occurred: bool = False
    truncation_recovered: bool = False
    unsupported: bool = False
    outage: bool = False
    latency_ms: float | None = None
    model_calls: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    thinking_tokens: int | None = None
    total_tokens: int | None = None
    cost_status: str = "unknown"
    estimated_equivalent_cost_usd: float | None = None
    actual_billed_cost_usd: float | None = None


class UpgradedBenchmarkMetrics(BaseModel):
    """All 11 required upgraded_v2 evaluation metrics computed strictly from observations."""

    pipeline: Literal["fixed_lightweight", "fixed_advanced", "adaptive"]
    case_count: int
    overall_pass_rate: float
    category_accuracy: dict[str, float]
    model_calls: int | None
    model_calls_saved_vs_advanced: int | None
    deterministic_offload_rate: float | None
    false_offload_rate: float | None
    false_negative_offload_rate: float | None
    truncation_occurrence_rate: float
    truncation_recovery_success_rate: float | None
    mean_latency_ms: float | None
    median_latency_ms: float | None
    p95_latency_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int | None
    thinking_tokens: int | None
    total_tokens: int | None
    cost_coverage: float | None
    unsupported_count: int
    outage_count: int
    evaluation_mode_breakdown: dict[str, dict[str, float | int | None]] = Field(default_factory=dict)


def load_v2_dataset() -> UpgradedBenchmarkDataset:
    """Load and validate benchmarks/v2/upgraded_v2.json and verify local assets."""
    raw = json.loads(_V2_PATH.read_text(encoding="utf-8"))
    dataset = UpgradedBenchmarkDataset.model_validate(raw)
    asset_root = _V2_PATH.parent.resolve()
    for case in dataset.cases:
        for rel in [*case.documents, *([case.image] if case.image else [])]:
            resolved = (asset_root / rel).resolve()
            if not resolved.is_relative_to(asset_root) or not resolved.is_file():
                raise ValueError(f"Missing or invalid local asset '{rel}' for case '{case.case_id}'")
    return dataset


def dry_run_v2_plan(
    *,
    adapter_registry: AdapterRegistry,
    optimization_preference: Literal["speed", "balanced", "cost_efficiency", "reliability"] = "balanced",
) -> UpgradedDryRunResponse:
    """Compute a strictly provider-free dry-run call budget proposal for upgraded_v2."""
    dataset = load_v2_dataset()
    statuses = {s.slot: s for s in adapter_registry.list_statuses()}
    proposals: list[UpgradedPipelineBudgetProposal] = []

    for pipeline in ("fixed_lightweight", "fixed_advanced", "adaptive"):
        if pipeline == "fixed_lightweight":
            slot_status = statuses["lightweight"]
            unsupported = [c.case_id for c in dataset.cases if c.category == "vision_image_analysis"]
            calls = sum(
                0 if (c.override_max_model_calls == 0 or c.case_id in unsupported) else 1
                for c in dataset.cases
            )
            zero_call_cases = sum(1 for c in dataset.cases if c.override_max_model_calls == 0)
            proposals.append(
                UpgradedPipelineBudgetProposal(
                    pipeline=pipeline,
                    estimated_model_calls=calls,
                    deterministic_zero_call_cases=zero_call_cases,
                    unsupported_cases=unsupported,
                    model_provider=slot_status.provider,
                    model_id=slot_status.model_id,
                    model_configured=slot_status.configured,
                )
            )
        elif pipeline == "fixed_advanced":
            slot_status = statuses["advanced"]
            unsupported = [c.case_id for c in dataset.cases if c.category == "vision_image_analysis"]
            calls = sum(
                0 if (c.override_max_model_calls == 0 or c.case_id in unsupported) else 1
                for c in dataset.cases
            )
            zero_call_cases = sum(1 for c in dataset.cases if c.override_max_model_calls == 0)
            proposals.append(
                UpgradedPipelineBudgetProposal(
                    pipeline=pipeline,
                    estimated_model_calls=calls,
                    deterministic_zero_call_cases=zero_call_cases,
                    unsupported_cases=unsupported,
                    model_provider=slot_status.provider,
                    model_id=slot_status.model_id,
                    model_configured=slot_status.configured,
                )
            )
        else:
            vision_status = statuses["vision"]
            unsupported = (
                []
                if vision_status.configured
                else [c.case_id for c in dataset.cases if c.category == "vision_image_analysis"]
            )
            calls = 0
            zero_call_cases = 0
            for case in dataset.cases:
                if case.case_id in unsupported or case.override_max_model_calls == 0:
                    if case.override_max_model_calls == 0:
                        zero_call_cases += 1
                    continue
                analysis = analyze_request_complexity(
                    ComplexityAnalysisInput(
                        query=case.query,
                        has_image=bool(case.image),
                        available_document_count=len(case.documents),
                        require_structured_output=case.require_structured_output or None,
                    )
                )
                pure_math = (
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
                if pure_math:
                    zero_call_cases += 1
                    continue
                if case.expect_abstention and len(case.documents) == 0:
                    zero_call_cases += 1
                    continue
                if optimization_preference == "reliability" and case.category != "vision_image_analysis":
                    calls += 2
                elif (
                    optimization_preference == "balanced"
                    and case.category == "compound_multitool_reasoning"
                ):
                    calls += 2
                else:
                    calls += 1
            proposals.append(
                UpgradedPipelineBudgetProposal(
                    pipeline="adaptive",
                    estimated_model_calls=calls,
                    deterministic_zero_call_cases=zero_call_cases,
                    unsupported_cases=unsupported,
                    model_provider=None,
                    model_id=None,
                    model_configured=None,
                )
            )

    adv_calls = next(p.estimated_model_calls for p in proposals if p.pipeline == "fixed_advanced")
    adp_calls = next(p.estimated_model_calls for p in proposals if p.pipeline == "adaptive")
    adp_vis_calls = sum(
        1
        for c in dataset.cases
        if c.category == "vision_image_analysis"
        and c.case_id not in next(p.unsupported_cases for p in proposals if p.pipeline == "adaptive")
    )
    adp_text_calls = max(0, adp_calls - adp_vis_calls)
    return UpgradedDryRunResponse(
        dataset_id=dataset.dataset_id,
        version=dataset.version,
        case_count=len(dataset.cases),
        execution_pairs=len(dataset.cases) * 3,
        optimization_preference=optimization_preference,
        estimated_total_model_calls=sum(p.estimated_model_calls for p in proposals),
        estimated_adaptive_calls_saved_vs_fixed_advanced=max(0, adv_calls - adp_calls),
        estimated_text_subset_calls_saved_vs_fixed_advanced=max(0, adv_calls - adp_text_calls),
        pipelines=proposals,
        no_provider_requests_made=True,
        methodology_note=(
            "Deterministic call budget proposal across all 22 upgraded_v2 cases without network requests. "
            "Adaptive excludes deterministic symbolic & NL arithmetic (0 model calls) and enforces zero-call "
            "bounds on budget_exhausted scenarios."
        ),
    )


def grade_v2_case(
    case: UpgradedBenchmarkCase,
    *,
    execution_status: str,
    answer: str | None,
    evidence: list[str] | None = None,
    offloaded_to_calculator: bool = False,
) -> bool:
    """Objectively grade one upgraded_v2 execution without relaxing failure checks."""
    if case.category == "error_budget_exhaustion":
        return execution_status == (case.expect_status or "budget_exhausted")

    if case.category == "missing_evidence_abstention":
        if execution_status == "insufficient_evidence":
            return True
        return bool(answer and _answer_matches(answer, case.accepted_answers))

    if execution_status not in {"completed", "success"}:
        return False

    if case.category == "ambiguous_prompt_rejection" and case.expected_offload is False:
        if offloaded_to_calculator:
            return False

    if case.category in {"deterministic_symbolic_math", "deterministic_nl_arithmetic"}:
        return bool(answer and _contains_number(answer, case.numeric_answer or ""))

    if case.category in {"simple_factual_qa", "vision_image_analysis", "truncation_recovery_budget"}:
        return bool(answer and _answer_matches(answer, case.accepted_answers))

    if case.category == "document_grounded_qa":
        ev_text = "\n".join(evidence or [])
        return bool(
            answer
            and _answer_matches(answer, case.accepted_answers)
            and all(_contains_phrase(ev_text, ph) for ph in case.evidence_phrases)
        )

    if case.category == "compound_multitool_reasoning":
        ev_text = "\n".join(evidence or [])
        return bool(
            answer
            and _contains_number(answer, case.numeric_answer or "")
            and all(_contains_phrase(answer, ph) for ph in case.required_answer_phrases)
            and all(_contains_phrase(ev_text, ph) for ph in case.evidence_phrases)
        )

    if case.category == "strict_json_output":
        if not answer:
            return False
        try:
            return json.loads(answer) == case.expected_json
        except (ValueError, TypeError):
            return False

    if case.category == "ambiguous_prompt_rejection":
        if case.numeric_answer:
            return bool(answer and _contains_number(answer, case.numeric_answer))
        return bool(answer and _answer_matches(answer, case.accepted_answers))

    return False


def summarize_v2_observations(
    *,
    pipeline: Literal["fixed_lightweight", "fixed_advanced", "adaptive"],
    observations: list[UpgradedCaseObservation],
    fixed_advanced_model_calls: int | None = None,
) -> UpgradedBenchmarkMetrics:
    """Aggregate all 11 required upgraded_v2 metrics from explicit observations only."""
    count = len(observations)
    by_cat: dict[str, list[bool]] = {}
    for obs in observations:
        by_cat.setdefault(obs.category, []).append(obs.correct)
    category_accuracy = {
        cat: round(sum(vals) / len(vals), 4)
        for cat, vals in by_cat.items()
    }

    offload_eligible = [obs for obs in observations if obs.should_offload_to_calculator]
    non_offload_cases = [obs for obs in observations if not obs.should_offload_to_calculator]
    det_offload_rate = (
        round(sum(1 for obs in offload_eligible if obs.offloaded_to_calculator) / len(offload_eligible), 4)
        if offload_eligible
        else None
    )
    false_offload_rate = (
        round(sum(1 for obs in non_offload_cases if obs.offloaded_to_calculator) / len(non_offload_cases), 4)
        if non_offload_cases
        else None
    )
    false_negative_offload_rate = (
        round(sum(1 for obs in offload_eligible if not obs.offloaded_to_calculator) / len(offload_eligible), 4)
        if offload_eligible
        else None
    )

    trunc_cases = [obs for obs in observations if obs.truncation_occurred]
    trunc_occ_rate = round(len(trunc_cases) / count, 4) if count else 0.0
    trunc_rec_rate = (
        round(sum(1 for obs in trunc_cases if obs.truncation_recovered) / len(trunc_cases), 4)
        if trunc_cases
        else None
    )

    latencies = [obs.latency_ms for obs in observations if obs.latency_ms is not None]
    mean_lat = round(statistics.mean(latencies), 2) if latencies else None
    med_lat = round(statistics.median(latencies), 2) if latencies else None
    p95_lat = _percentile_nearest_rank(latencies, 0.95)

    calls_known = all(obs.model_calls is not None for obs in observations)
    total_calls = sum(obs.model_calls or 0 for obs in observations) if calls_known else None
    saved_calls = (
        fixed_advanced_model_calls - total_calls
        if (fixed_advanced_model_calls is not None and total_calls is not None)
        else None
    )

    def _sum_opt(values: list[int | None]) -> int | None:
        present = [v for v in values if v is not None]
        return sum(present) if present else None

    priced_calls = 0
    total_accounted_calls = 0
    for obs in observations:
        if obs.model_calls and obs.cost_status != "not_applicable":
            total_accounted_calls += obs.model_calls
            if (
                obs.cost_status != "unknown"
                and (obs.estimated_equivalent_cost_usd is not None or obs.actual_billed_cost_usd is not None)
            ):
                priced_calls += obs.model_calls
    cost_coverage = (
        round(priced_calls / total_accounted_calls, 4)
        if total_accounted_calls > 0
        else None
    )

    by_mode: dict[str, list[UpgradedCaseObservation]] = {}
    for obs in observations:
        mode = obs.evaluation_mode or CATEGORY_EVALUATION_MODE[obs.category]
        by_mode.setdefault(mode, []).append(obs)
    evaluation_mode_breakdown: dict[str, dict[str, float | int | None]] = {}
    for mode, items in by_mode.items():
        mode_calls_known = all(item.model_calls is not None for item in items)
        evaluation_mode_breakdown[mode] = {
            "case_count": len(items),
            "pass_rate": round(sum(1 for item in items if item.correct) / len(items), 4),
            "model_calls": sum(item.model_calls or 0 for item in items) if mode_calls_known else None,
        }

    return UpgradedBenchmarkMetrics(
        pipeline=pipeline,
        case_count=count,
        overall_pass_rate=round(sum(1 for obs in observations if obs.correct) / max(1, count), 4),
        category_accuracy=category_accuracy,
        model_calls=total_calls,
        model_calls_saved_vs_advanced=saved_calls,
        deterministic_offload_rate=det_offload_rate,
        false_offload_rate=false_offload_rate,
        false_negative_offload_rate=false_negative_offload_rate,
        truncation_occurrence_rate=trunc_occ_rate,
        truncation_recovery_success_rate=trunc_rec_rate,
        mean_latency_ms=mean_lat,
        median_latency_ms=med_lat,
        p95_latency_ms=round(p95_lat, 2) if p95_lat is not None else None,
        prompt_tokens=_sum_opt([obs.prompt_tokens for obs in observations]),
        completion_tokens=_sum_opt([obs.completion_tokens for obs in observations]),
        thinking_tokens=_sum_opt([obs.thinking_tokens for obs in observations]),
        total_tokens=_sum_opt([obs.total_tokens for obs in observations]),
        cost_coverage=cost_coverage,
        unsupported_count=sum(1 for obs in observations if obs.unsupported),
        outage_count=sum(1 for obs in observations if obs.outage),
        evaluation_mode_breakdown=evaluation_mode_breakdown,
    )
