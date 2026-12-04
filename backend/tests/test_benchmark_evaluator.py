"""Tests for versioned benchmark datasets, objective grading, and telemetry aggregation."""

import json
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

from app.benchmark.evaluator import (
    BenchmarkCase,
    BenchmarkObservation,
    load_dataset,
    grade_case,
    summarize_observations,
)


def _case_by_id(cases: list[BenchmarkCase], case_id: str) -> BenchmarkCase:
    return next(case for case in cases if case.case_id == case_id)


def test_versioned_full_and_smoke_datasets_validate_and_reference_local_assets() -> None:
    full = load_dataset("full")
    smoke = load_dataset("smoke")

    assert full.version == "1.0.0"
    assert len(full.cases) == 20
    assert {case.category for case in full.cases} == {
        "arithmetic",
        "factual",
        "document",
        "compound",
        "json",
        "vision",
    }
    assert len(smoke.cases) == 6
    assert all(case.category in {item.category for item in full.cases} for case in smoke.cases)
    smoke_vision = _case_by_id(smoke.cases, "smoke-vision")
    assert smoke_vision.accepted_answers == ["red triangle"]
    asset_root = Path(__file__).resolve().parents[1] / "benchmarks" / "v1"
    for case in full.cases:
        if case.category in {"document", "compound"}:
            document_text = "\n".join(
                (asset_root / document).read_text(encoding="utf-8")
                for document in case.documents
            )
            for phrase in case.evidence_phrases:
                assert phrase.casefold() in document_text.casefold(), (case.case_id, phrase)
        if case.image is not None:
            with Image.open(asset_root / case.image) as image:
                assert image.format == "PNG"
                assert image.size == (48, 48)
                assert (asset_root / case.image).stat().st_size < 1024


def test_dataset_validation_rejects_cases_missing_required_grading_data() -> None:
    with pytest.raises(ValidationError, match="numeric_answer"):
        BenchmarkCase(
            case_id="bad-arithmetic",
            category="arithmetic",
            query="Add two numbers.",
        )

    with pytest.raises(ValidationError, match="image asset"):
        BenchmarkCase(
            case_id="bad-vision",
            category="vision",
            query="Describe the shape.",
            accepted_answers=["circle"],
        )

    with pytest.raises(ValidationError, match="valid decimal"):
        BenchmarkCase(
            case_id="bad-number",
            category="arithmetic",
            query="Add two numbers.",
            numeric_answer="not a number",
        )


def test_each_category_grades_against_answer_key_and_document_evidence() -> None:
    dataset = load_dataset("full")
    cases = dataset.cases
    outputs = {
        "arith-001": ("The product is 8,892.", []),
        "fact-001": ("Lisbon is the capital.", []),
        "doc-001": ("The interval is every 90 days.", ["Inspection interval is 90 days."]),
        "comp-003": (
            "42 seedlings remain in the greenhouse.",
            [
                "The trial has 9 trays with 6 seedlings in each tray.",
                "Two trays are moved outside.",
            ],
        ),
        "json-001": (json.dumps({"route": "calculator", "requires_model": False}), []),
        "vision-001": ("The image shows a red triangle.", []),
    }

    for case_id, (answer, evidence) in outputs.items():
        result = grade_case(_case_by_id(cases, case_id), answer, evidence=evidence)
        assert result.passed, (case_id, result.checks)


def test_grader_rejects_wrong_answers_missing_evidence_and_invalid_json() -> None:
    dataset = load_dataset("full")
    arithmetic = grade_case(_case_by_id(dataset.cases, "arith-001"), "The answer is 8,8920.")
    document = grade_case(
        _case_by_id(dataset.cases, "doc-001"),
        "The interval is every 90 days.",
        evidence=["The maintenance is reviewed regularly."],
    )
    structured = grade_case(_case_by_id(dataset.cases, "json-001"), '{"route": "calculator",}')
    wrong_vision = grade_case(
        _case_by_id(load_dataset("smoke").cases, "smoke-vision"),
        "The image shows a blue triangle.",
    )

    assert not arithmetic.passed
    assert not document.checks["document_evidence_present"]
    assert not structured.checks["valid_json"]
    assert not structured.passed
    assert not wrong_vision.passed


def test_failed_execution_is_not_graded_as_a_completed_answer() -> None:
    case = _case_by_id(load_dataset("full").cases, "fact-001")
    result = grade_case(case, "Lisbon", execution_status="failed")

    assert result.completed is False
    assert result.passed is False
    assert result.checks == {"execution_completed": False}
    assert "failed" in (result.failure_reason or "")


def test_metric_aggregation_reports_quality_latency_calls_tokens_and_cost_coverage() -> None:
    metrics = summarize_observations(
        [
            BenchmarkObservation(
                case_id="one",
                completed=True,
                correct=True,
                latency_ms=100,
                model_calls=1,
                total_tokens=30,
                estimated_equivalent_cost_usd=0.01,
            ),
            BenchmarkObservation(
                case_id="two",
                completed=False,
                correct=False,
                latency_ms=250,
                model_calls=2,
                total_tokens=None,
            ),
            BenchmarkObservation(
                case_id="three",
                completed=True,
                correct=True,
                latency_ms=300,
                model_calls=0,
                total_tokens=0,
                actual_billed_cost_usd=0,
            ),
        ]
    )

    assert metrics.accuracy == pytest.approx(2 / 3)
    assert metrics.completion_rate == pytest.approx(2 / 3)
    assert metrics.median_latency_ms == 200
    assert metrics.p95_latency_ms == 300
    assert metrics.latency_observations == 2
    assert metrics.model_calls == 3
    assert metrics.total_tokens is None
    assert metrics.token_counts_reported_cases == 2
    assert metrics.cost_coverage == pytest.approx(1 / 3)
    assert metrics.priced_model_calls == 1
    assert metrics.unknown_cost_model_calls == 2


def test_missing_call_counts_and_empty_metric_inputs_remain_explicit() -> None:
    metrics = summarize_observations(
        [
            BenchmarkObservation(
                case_id="known",
                completed=True,
                correct=True,
                model_calls=1,
                total_tokens=12,
            ),
            BenchmarkObservation(
                case_id="missing",
                completed=True,
                correct=False,
                model_calls=None,
                total_tokens=None,
            ),
        ]
    )

    assert metrics.model_calls is None
    assert metrics.model_calls_reported_cases == 1
    assert metrics.total_tokens is None
    assert metrics.token_counts_reported_cases == 1
    assert metrics.cost_coverage is None
    assert metrics.unknown_cost_model_calls is None
    with pytest.raises(ValidationError, match="cannot be marked correct"):
        BenchmarkObservation(
            case_id="failed-but-correct",
            completed=False,
            correct=True,
        )
    with pytest.raises(ValueError, match="at least one"):
        summarize_observations([])


def test_cost_coverage_excludes_failed_and_unknown_free_tier_calls() -> None:
    metrics = summarize_observations(
        [
            BenchmarkObservation(
                case_id="priced-ok",
                completed=True,
                correct=True,
                latency_ms=120,
                model_calls=1,
                total_tokens=20,
                cost_status="estimated",
                estimated_equivalent_cost_usd=0.02,
            ),
            BenchmarkObservation(
                case_id="unknown-free-tier",
                completed=True,
                correct=True,
                latency_ms=140,
                model_calls=1,
                total_tokens=20,
                cost_status="unknown",
                actual_billed_cost_usd=0.0,
            ),
            BenchmarkObservation(
                case_id="failed-call",
                completed=False,
                correct=False,
                latency_ms=200,
                model_calls=2,
                cost_status="unknown",
                actual_billed_cost_usd=0.0,
            ),
            BenchmarkObservation(
                case_id="deterministic-zero-calls",
                completed=True,
                correct=True,
                latency_ms=1,
                model_calls=0,
                cost_status="not_applicable",
                actual_billed_cost_usd=0.0,
                estimated_equivalent_cost_usd=0.0,
            ),
        ]
    )

    assert metrics.priced_model_calls == 1
    assert metrics.unknown_cost_model_calls == 3
    assert metrics.cost_coverage == pytest.approx(1 / 4)


def test_token_aggregation_distinguishes_known_zero_not_applicable_and_unknown() -> None:
    # 1. Completed zero-call deterministic execution + measured LLM calls -> valid sum
    with_zero = summarize_observations(
        [
            BenchmarkObservation(
                case_id="calc-case",
                completed=True,
                correct=True,
                latency_ms=2.0,
                model_calls=0,
                total_tokens=None,
                cost_status="not_applicable",
            ),
            BenchmarkObservation(
                case_id="llm-case",
                completed=True,
                correct=True,
                latency_ms=100.0,
                model_calls=1,
                total_tokens=45,
                cost_status="unknown",
            ),
        ]
    )
    assert with_zero.total_tokens == 45
    assert with_zero.token_counts_reported_cases == 2
    assert with_zero.zero_call_token_cases == 1
    assert with_zero.unknown_token_cases == 0

    # 2. Unsupported modality (not_applicable) does not break sum across supported calls
    with_unsupported = summarize_observations(
        [
            BenchmarkObservation(
                case_id="text-case",
                completed=True,
                correct=True,
                latency_ms=90.0,
                model_calls=1,
                total_tokens=30,
                cost_status="unknown",
            ),
            BenchmarkObservation(
                case_id="unsupported-vision",
                completed=False,
                correct=False,
                latency_ms=0.1,
                model_calls=0,
                total_tokens=None,
                cost_status="not_applicable",
            ),
        ]
    )
    assert with_unsupported.total_tokens == 30
    assert with_unsupported.token_counts_reported_cases == 1
    assert with_unsupported.not_applicable_token_cases == 1
    assert with_unsupported.unknown_token_cases == 0

    # 3. Missing token usage on a provider-calling execution preserves total_tokens=None
    with_missing_usage = summarize_observations(
        [
            BenchmarkObservation(
                case_id="zero-calc",
                completed=True,
                correct=True,
                model_calls=0,
                cost_status="not_applicable",
            ),
            BenchmarkObservation(
                case_id="provider-missing",
                completed=True,
                correct=True,
                model_calls=1,
                total_tokens=None,
                cost_status="unknown",
            ),
        ]
    )
    assert with_missing_usage.total_tokens is None
    assert with_missing_usage.zero_call_token_cases == 1
    assert with_missing_usage.unknown_token_cases == 1
