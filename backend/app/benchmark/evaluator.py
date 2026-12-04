"""Versioned offline benchmark dataset validation, grading, and metric aggregation."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import re
import statistics
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

BenchmarkCategory = Literal[
    "arithmetic",
    "factual",
    "document",
    "compound",
    "json",
    "vision",
]
BenchmarkSuite = Literal["full", "smoke"]

_FULL_DISTRIBUTION = {
    "arithmetic": 5,
    "factual": 4,
    "document": 4,
    "compound": 3,
    "json": 2,
    "vision": 2,
}
_COMPLETED_STATUSES = {"completed", "success"}
_NUMBER_PATTERN = re.compile(
    r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.])"
)
_WORD_PATTERN = re.compile(r"[a-z0-9]+")


class BenchmarkDatasetError(ValueError):
    """Raised when a benchmark manifest or one of its assets is invalid."""


class BenchmarkCase(BaseModel):
    """Single objective evaluation case with optional local document or image assets."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    category: BenchmarkCategory
    query: str = Field(min_length=1)
    accepted_answers: list[str] = Field(default_factory=list)
    numeric_answer: str | None = None
    required_answer_phrases: list[str] = Field(default_factory=list)
    evidence_phrases: list[str] = Field(default_factory=list)
    expected_json: dict[str, object] | list[object] | None = None
    documents: list[str] = Field(default_factory=list)
    image: str | None = None

    @model_validator(mode="after")
    def validate_grading_fields(self) -> BenchmarkCase:
        """Require the answer key and assets needed by each category's grader."""
        for phrases in (
            self.accepted_answers,
            self.required_answer_phrases,
            self.evidence_phrases,
        ):
            if any(not phrase.strip() for phrase in phrases):
                raise ValueError("answer and evidence phrases must be non-empty")
        if self.numeric_answer is not None:
            try:
                numeric_answer = Decimal(self.numeric_answer.replace(",", ""))
            except InvalidOperation as exc:
                raise ValueError("numeric_answer must be a valid decimal number") from exc
            if not numeric_answer.is_finite():
                raise ValueError("numeric_answer must be finite")
        if self.category == "arithmetic" and self.numeric_answer is None:
            raise ValueError("arithmetic cases require numeric_answer")
        if self.category in {"factual", "vision"} and not self.accepted_answers:
            raise ValueError(f"{self.category} cases require accepted_answers")
        if self.category == "document":
            if not self.accepted_answers or not self.evidence_phrases or not self.documents:
                raise ValueError(
                    "document cases require accepted_answers, evidence_phrases, and documents"
                )
        if self.category == "compound":
            if (
                self.numeric_answer is None
                or not self.required_answer_phrases
                or not self.evidence_phrases
                or not self.documents
            ):
                raise ValueError(
                    "compound cases require numeric_answer, answer/evidence phrases, and documents"
                )
        if self.category == "json" and self.expected_json is None:
            raise ValueError("json cases require expected_json")
        if self.category == "vision" and self.image is None:
            raise ValueError("vision cases require an image asset")
        return self


class BenchmarkDataset(BaseModel):
    """Validated, versioned benchmark suite."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(min_length=1)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    suite: BenchmarkSuite
    cases: list[BenchmarkCase] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_suite_shape(self) -> BenchmarkDataset:
        """Reject duplicate IDs and suite counts that diverge from the published design."""
        ids = [case.case_id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case_id values must be unique within a dataset")
        counts = Counter(case.category for case in self.cases)
        if self.suite == "full" and (
            len(self.cases) != 20 or dict(counts) != _FULL_DISTRIBUTION
        ):
            raise ValueError(
                f"full suite must contain 20 cases with distribution {_FULL_DISTRIBUTION}"
            )
        if self.suite == "smoke" and (
            len(self.cases) != 6 or dict(counts) != {key: 1 for key in _FULL_DISTRIBUTION}
        ):
            raise ValueError("smoke suite must contain one case from each of the six categories")
        return self


class BenchmarkGrade(BaseModel):
    """Objective per-case grade with named checks and explicit execution completion."""

    case_id: str
    passed: bool
    completed: bool
    checks: dict[str, bool]
    failure_reason: str | None = None


class BenchmarkObservation(BaseModel):
    """One case's grade and measured execution telemetry; absent values remain absent."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    completed: bool
    correct: bool
    latency_ms: float | None = Field(default=None, ge=0)
    model_calls: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cost_status: str | None = None
    actual_billed_cost_usd: float | None = Field(default=None, ge=0)
    estimated_equivalent_cost_usd: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def failed_cases_cannot_be_correct(self) -> BenchmarkObservation:
        """Prevent failed executions from inflating answer accuracy."""
        if not self.completed and self.correct:
            raise ValueError("an incomplete execution cannot be marked correct")
        return self


class BenchmarkMetrics(BaseModel):
    """Suite-level quality and telemetry metrics with explicit measurement coverage."""

    case_count: int
    accuracy: float
    completion_rate: float
    median_latency_ms: float | None
    p95_latency_ms: float | None
    latency_observations: int
    model_calls: int | None
    model_calls_reported_cases: int
    total_tokens: int | None
    token_counts_reported_cases: int
    zero_call_token_cases: int = 0
    not_applicable_token_cases: int = 0
    unknown_token_cases: int = 0
    cost_coverage: float | None
    priced_model_calls: int
    unknown_cost_model_calls: int | None


def _normalize_words(value: str) -> list[str]:
    return _WORD_PATTERN.findall(value.casefold())


def _contains_phrase(text: str, phrase: str) -> bool:
    words = _normalize_words(text)
    expected = _normalize_words(phrase)
    if not expected or len(expected) > len(words):
        return False
    return any(words[index : index + len(expected)] == expected for index in range(len(words)))


def _contains_number(text: str, expected: str) -> bool:
    try:
        expected_value = Decimal(expected.replace(",", ""))
    except InvalidOperation:
        return False
    searchable_text = re.sub(r"\.(?=\s|$)", " ", text)
    for match in _NUMBER_PATTERN.finditer(searchable_text):
        try:
            if Decimal(match.group(0).replace(",", "")) == expected_value:
                return True
        except InvalidOperation:
            continue
    return False


def _answer_matches(answer: str, accepted_answers: list[str]) -> bool:
    return any(_contains_phrase(answer, candidate) for candidate in accepted_answers)


def grade_case(
    case: BenchmarkCase,
    answer: str | None,
    *,
    execution_status: str = "completed",
    evidence: list[str] | tuple[str, ...] = (),
) -> BenchmarkGrade:
    """Grade an answer using category-specific deterministic checks and provided evidence."""
    completed = execution_status in _COMPLETED_STATUSES
    if not completed:
        return BenchmarkGrade(
            case_id=case.case_id,
            passed=False,
            completed=False,
            checks={"execution_completed": False},
            failure_reason=f"Execution ended with status '{execution_status}'.",
        )
    if answer is None or not answer.strip():
        return BenchmarkGrade(
            case_id=case.case_id,
            passed=False,
            completed=True,
            checks={"answer_present": False},
            failure_reason="Execution completed without a non-empty answer.",
        )

    checks: dict[str, bool] = {}
    if case.category == "arithmetic":
        checks["numeric_answer_matches"] = _contains_number(answer, case.numeric_answer or "")
    elif case.category in {"factual", "vision"}:
        checks["accepted_answer_matches"] = _answer_matches(answer, case.accepted_answers)
    elif case.category == "document":
        checks["accepted_answer_matches"] = _answer_matches(answer, case.accepted_answers)
        evidence_text = "\n".join(evidence)
        checks["document_evidence_present"] = all(
            _contains_phrase(evidence_text, phrase) for phrase in case.evidence_phrases
        )
    elif case.category == "compound":
        checks["numeric_answer_matches"] = _contains_number(answer, case.numeric_answer or "")
        checks["required_answer_phrases_match"] = all(
            _contains_phrase(answer, phrase) for phrase in case.required_answer_phrases
        )
        evidence_text = "\n".join(evidence)
        checks["document_evidence_present"] = all(
            _contains_phrase(evidence_text, phrase) for phrase in case.evidence_phrases
        )
    elif case.category == "json":
        try:
            decoded = json.loads(answer)
        except (json.JSONDecodeError, TypeError):
            checks["valid_json"] = False
            checks["json_matches_expected"] = False
        else:
            checks["valid_json"] = True
            checks["json_matches_expected"] = decoded == case.expected_json

    passed = all(checks.values())
    return BenchmarkGrade(
        case_id=case.case_id,
        passed=passed,
        completed=True,
        checks=checks,
        failure_reason=None if passed else "One or more objective answer checks failed.",
    )


def _percentile_nearest_rank(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return ordered[rank - 1]


def summarize_observations(
    observations: list[BenchmarkObservation],
) -> BenchmarkMetrics:
    """Aggregate quality and telemetry while marking partial or missing measurements."""
    if not observations:
        raise ValueError("at least one benchmark observation is required")

    count = len(observations)
    completed_count = sum(observation.completed for observation in observations)
    latencies = [
        observation.latency_ms
        for observation in observations
        if observation.completed and observation.latency_ms is not None
    ]
    reported_model_cases = sum(observation.model_calls is not None for observation in observations)
    model_calls = (
        sum(observation.model_calls or 0 for observation in observations)
        if reported_model_cases == count
        else None
    )
    reported_token_cases = 0
    zero_call_token_cases = 0
    not_applicable_token_cases = 0
    unknown_token_cases = 0
    known_tokens_sum = 0
    for observation in observations:
        if observation.completed and observation.model_calls == 0:
            zero_call_token_cases += 1
            reported_token_cases += 1
            known_tokens_sum += int(observation.total_tokens or 0)
        elif observation.total_tokens is not None:
            reported_token_cases += 1
            known_tokens_sum += observation.total_tokens
        elif (
            not observation.completed
            and observation.model_calls == 0
            and observation.cost_status == "not_applicable"
        ):
            not_applicable_token_cases += 1
        else:
            unknown_token_cases += 1

    total_tokens = (
        known_tokens_sum
        if unknown_token_cases == 0 and reported_token_cases > 0
        else None
    )

    priced_calls = 0
    unknown_cost_calls = 0
    unknown_call_count = False
    for observation in observations:
        if observation.model_calls is None:
            unknown_call_count = True
            continue
        if observation.model_calls == 0 or observation.cost_status == "not_applicable":
            continue
        if not observation.completed or observation.cost_status == "unknown":
            unknown_cost_calls += observation.model_calls
            continue
        has_cost = (
            observation.estimated_equivalent_cost_usd is not None
            or observation.actual_billed_cost_usd is not None
        )
        if has_cost:
            priced_calls += observation.model_calls
        else:
            unknown_cost_calls += observation.model_calls

    total_known_model_calls = None if unknown_call_count else priced_calls + unknown_cost_calls
    cost_coverage = (
        priced_calls / total_known_model_calls
        if total_known_model_calls is not None and total_known_model_calls > 0
        else None
    )
    return BenchmarkMetrics(
        case_count=count,
        accuracy=sum(observation.correct for observation in observations) / count,
        completion_rate=completed_count / count,
        median_latency_ms=statistics.median(latencies) if latencies else None,
        p95_latency_ms=_percentile_nearest_rank(latencies, 0.95),
        latency_observations=len(latencies),
        model_calls=model_calls,
        model_calls_reported_cases=reported_model_cases,
        total_tokens=total_tokens,
        token_counts_reported_cases=reported_token_cases,
        zero_call_token_cases=zero_call_token_cases,
        not_applicable_token_cases=not_applicable_token_cases,
        unknown_token_cases=unknown_token_cases,
        cost_coverage=cost_coverage,
        priced_model_calls=priced_calls,
        unknown_cost_model_calls=None if unknown_call_count else unknown_cost_calls,
    )


def load_dataset(suite: BenchmarkSuite = "full") -> BenchmarkDataset:
    """Load a checked-in versioned suite and verify that every referenced asset is local."""
    dataset_path = (
        Path(__file__).resolve().parents[2]
        / "benchmarks"
        / "v1"
        / f"{suite}.json"
    )
    try:
        raw_data = json.loads(dataset_path.read_text(encoding="utf-8"))
        dataset = BenchmarkDataset.model_validate(raw_data)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise BenchmarkDatasetError(f"Unable to load {suite} benchmark dataset: {exc}") from exc

    asset_root = dataset_path.parent.resolve()
    for case in dataset.cases:
        for asset in [*case.documents, *([case.image] if case.image else [])]:
            asset_path = (asset_root / asset).resolve()
            if not asset_path.is_relative_to(asset_root):
                raise BenchmarkDatasetError(
                    f"Case '{case.case_id}' references an asset outside the dataset directory."
                )
            if not asset_path.is_file():
                raise BenchmarkDatasetError(
                    f"Case '{case.case_id}' references missing asset '{asset}'."
                )
    return dataset
