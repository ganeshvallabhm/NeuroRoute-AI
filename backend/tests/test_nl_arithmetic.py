"""Unit and integration tests for Priority 4 conservative natural-language arithmetic normalization."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.main import create_app


def _offline_settings() -> Settings:
    return Settings(
        _env_file=None,
        neuroroute_database_url="sqlite:///:memory:",
        gemini_api_key="test-gemini-secret-never-leak",
        neuroroute_lightweight_provider="gemini",
        neuroroute_lightweight_model_id="gemini-3.5-flash-lite",
        neuroroute_lightweight_base_url="https://generativelanguage.googleapis.com/v1beta",
        neuroroute_lightweight_api_key_env="GEMINI_API_KEY",
        neuroroute_advanced_provider="gemini",
        neuroroute_advanced_model_id="gemini-3-flash-preview",
        neuroroute_advanced_base_url="https://generativelanguage.googleapis.com/v1beta",
        neuroroute_advanced_api_key_env="GEMINI_API_KEY",
    )


DEV_SUPPORTED_NL_QUERIES = [
    ("Divide 144 by 12", "12"),
    ("Multiply 125 by 48", "6000"),
    ("Add 125 and 375", "500"),
    ("Subtract 75 from 6000", "5925"),
    ("What is 15 percent of 2400?", "360"),
    ("Calculate the sum of 12, 18 and 30", "60"),
]

UNSEEN_NL_QUERIES = [
    ("What is 25% of 400?", "100"),
    ("Compute 900 divided by 15", "60"),
    ("Find 18 times 40", "720"),
    ("1200 minus 350", "850"),
    ("Calculate the average of 10, 20, 30 and 40", "25"),
    ("Square root of 225", "15"),
    ("1,200 plus 3,800", "5000"),
    ("2,500 * 4 - 500", "9500"),
    ("Find the product of 6, 7 and 10", "420"),
]


@pytest.mark.parametrize(("query", "expected_answer"), DEV_SUPPORTED_NL_QUERIES)
def test_p4_dev_supported_nl_arithmetic_executes_offline_with_zero_model_calls(
    query: str,
    expected_answer: str,
) -> None:
    provider_calls = 0

    def fail_if_called(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(500)

    app = create_app(settings=_offline_settings(), transport=httpx.MockTransport(fail_if_called))
    res = TestClient(app).post("/api/v1/infer", json={"query": query}).json()

    assert provider_calls == 0
    assert res["model_calls"] == 0
    assert res["budget_usage"]["http_attempts"] == 0
    assert res["execution_status"] == "completed"
    assert res["assurance_state"] == "verified"
    assert res["final_answer"] == expected_answer
    assert res["workflow_graph"]["nodes"][0]["component_id"] == "tool.calculator"


@pytest.mark.parametrize(("query", "expected_answer"), UNSEEN_NL_QUERIES)
def test_p4_unseen_heldout_nl_arithmetic_offload(
    query: str,
    expected_answer: str,
) -> None:
    provider_calls = 0

    def fail_if_called(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(500)

    app = create_app(settings=_offline_settings(), transport=httpx.MockTransport(fail_if_called))
    res = TestClient(app).post("/api/v1/infer", json={"query": query}).json()

    assert provider_calls == 0
    assert res["model_calls"] == 0
    assert res["execution_status"] == "completed"
    assert res["assurance_state"] == "verified"
    assert res["final_answer"] == expected_answer


@pytest.mark.parametrize(
    "query",
    [
        "What is the difference between 10 and 25?",
        "Divide it by 12",
        "Multiply that by 48",
        "$50 per seat, 3 seats: total cost?",
        "Increase 100 by 15 percent twice",
        "Divide 144 by 0",
        "According to the uploaded report, divide 144 by 12.",
        "Divide 144 by 12 and explain step by step.",
        "Add __import__('os') and 1",
        "Subtract eval('1') from 10",
        "2026-12-06",
        "Call 555-123-4567",
        "ID ABC-123-456",
        "Order ID INV-2026-8841",
    ],
)
def test_p4_ambiguous_doc_prose_and_malicious_queries_rejected_from_pure_shortcut(query: str) -> None:
    analysis = analyze_request_complexity(
        ComplexityAnalysisInput(query=query, available_document_count=1)
    )
    app = create_app(settings=_offline_settings())
    planner = app.state.orchestrator._planner
    from app.schemas.infer import InferRequest

    graph = planner.plan_initial_graph(request=InferRequest(query=query), analysis=analysis)
    # None of these ambiguous/doc-mixed/malicious prompts may take the zero-LLM pure calculator shortcut
    assert analysis.extracted_math_expression is None or any(
        n.component_id.startswith(("model.", "tool.tfidf_retriever")) for n in graph.nodes
    )
    if any(tok in query for tok in ("__import__", "eval(", "2026-12-06", "555-123-4567", "ABC-123-456", "INV-2026-8841", "difference between", "$50", "it by", "that by")):
        assert analysis.extracted_math_expression is None
