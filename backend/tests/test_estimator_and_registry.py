"""Tests for heuristic complexity estimator, compound classification, and component registry."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.main import create_app


def _client() -> TestClient:
    app = create_app(
        settings=Settings(_env_file=None, neuroroute_database_url="sqlite:///:memory:")
    )
    return TestClient(app)


def test_component_registry_lists_allowlisted_components_and_blocks_unknown() -> None:
    client = _client()

    resp = client.get("/api/v1/components")
    assert resp.status_code == 200
    data = resp.json()
    ids = {item["component_id"] for item in data["components"]}
    assert {
        "tool.calculator",
        "tool.document_ingestion",
        "tool.tfidf_retriever",
        "tool.vision_handler",
        "estimator.complexity",
        "model.lightweight",
        "model.advanced",
        "model.vision",
        "model.verifier",
    }.issubset(ids)

    single = client.get("/api/v1/components/tool.calculator")
    assert single.status_code == 200
    assert single.json()["uses_llm"] is False
    assert "properties" in single.json()["input_schema"]

    disallowed = client.get("/api/v1/components/tool.shell_exec")
    assert disallowed.status_code == 404


def test_complexity_estimator_profiles_and_compound_requests() -> None:
    # 1. Simple factual lookup
    simple = analyze_request_complexity(
        ComplexityAnalysisInput(query="What is the capital of Japan?")
    )
    assert simple.estimator_type == "heuristic_rules_v1"
    assert simple.is_trained_ml_model is False
    assert simple.complexity_band == "trivial_lookup"
    assert "model.lightweight" in simple.suggested_components
    assert simple.verification_required is False

    # 2. Pure deterministic arithmetic
    math_only = analyze_request_complexity(
        ComplexityAnalysisInput(query="Calculate 247 * 36")
    )
    assert math_only.extracted_math_expression == "247 * 36"
    assert "tool.calculator" in math_only.suggested_components
    assert math_only.complexity_band == "focused_single_tool"

    # 3. Document-grounded question
    doc_only = analyze_request_complexity(
        ComplexityAnalysisInput(
            query="Summarize the security policy in the uploaded document as JSON.",
            available_document_count=1,
        )
    )
    assert "tool.tfidf_retriever" in doc_only.suggested_components
    assert doc_only.structured_output_requested is True
    assert doc_only.verification_required is True

    # 4. Compound document + arithmetic + reasoning request
    compound = analyze_request_complexity(
        ComplexityAnalysisInput(
            query=(
                "Based on the uploaded invoice report, compute 247 * 36 and compare "
                "the trade-off against the annual budget, then verify the exact total."
            ),
            available_document_count=2,
        )
    )
    assert compound.complexity_band == "compound_multitool"
    assert "document_grounding" in compound.detected_task_types
    assert "arithmetic_calculation" in compound.detected_task_types
    assert "multi_step_reasoning" in compound.detected_task_types
    assert "tool.tfidf_retriever" in compound.suggested_components
    assert "tool.calculator" in compound.suggested_components
    assert "model.advanced" in compound.suggested_components
    assert "model.verifier" in compound.suggested_components

    # 5. Deep multimodal + document synthesis (more than 3 fixed buckets)
    multimodal = analyze_request_complexity(
        ComplexityAnalysisInput(
            query="Analyze this architecture diagram image and compare with the uploaded PDF.",
            has_image=True,
            available_document_count=1,
        )
    )
    assert multimodal.complexity_band == "deep_multimodal_synthesis"
    assert "tool.vision_handler" in multimodal.suggested_components
    assert "tool.tfidf_retriever" in multimodal.suggested_components


def test_complexity_estimator_known_limitations_and_ambiguity() -> None:
    # Known limitation: worded arithmetic without operators or math keywords is not extracted
    worded = analyze_request_complexity(
        ComplexityAnalysisInput(query="How many eggs are in half a dozen pairs?")
    )
    assert worded.extracted_math_expression is None
    assert len(worded.known_limitations) >= 2

    # Ambiguous underspecified query
    ambiguous = analyze_request_complexity(ComplexityAnalysisInput(query="Explain this"))
    assert ambiguous.ambiguity_detected is True


def test_complexity_analyze_api_uses_uploaded_doc_count_and_logs_telemetry() -> None:
    client = _client()
    client.post(
        "/api/v1/documents/upload",
        files={"file": ("policy.txt", b"Server unit cost is 36.", "text/plain")},
    )

    resp = client.post(
        "/api/v1/complexity/analyze",
        json={"query": "Using the uploaded document, calculate 247 * 36."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["analysis"]["available_document_count"] == 1
    assert body["analysis"]["complexity_band"] == "compound_multitool"

    run_detail = client.get(f"/api/v1/telemetry/runs/{body['run_id']}").json()
    assert run_detail["complexity_tier"] == "compound_multitool"
    assert run_detail["executions"][0]["component_id"] == "estimator.complexity"
