"""End-to-end Phase 2 tests for /api/v1/infer, escalation, insufficient evidence, and optimizer."""

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.main import create_app


def _gemini_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "neuroroute_database_url": "sqlite:///:memory:",
        "gemini_api_key": "test-gemini-secret-never-leak",
        "neuroroute_lightweight_provider": "gemini",
        "neuroroute_lightweight_model_id": "gemini-3.5-flash-lite",
        "neuroroute_lightweight_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_lightweight_api_key_env": "GEMINI_API_KEY",
        "neuroroute_advanced_provider": "gemini",
        "neuroroute_advanced_model_id": "gemini-3-flash-preview",
        "neuroroute_advanced_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_advanced_api_key_env": "GEMINI_API_KEY",
        "neuroroute_verifier_provider": "gemini",
        "neuroroute_verifier_model_id": "gemini-3-flash-preview",
        "neuroroute_verifier_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_verifier_api_key_env": "GEMINI_API_KEY",
        "neuroroute_retry_backoff_seconds": 0.0,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def test_infer_deterministic_math_and_budget_exhaustion() -> None:
    app = create_app(settings=_gemini_settings())
    client = TestClient(app)

    # Pure math: 0 model calls
    math_resp = client.post("/api/v1/infer", json={"query": "Calculate 247 * 36"})
    assert math_resp.status_code == 200
    body = math_resp.json()
    assert body["final_answer"] == "8892"
    assert body["model_calls"] == 0
    assert body["execution_status"] == "completed"
    assert body["confidence"]["level"] == "high"

    # Workflow endpoint inspection
    wf = client.get(f"/api/v1/infer/{body['run_id']}/workflow")
    assert wf.status_code == 200
    assert wf.json()["workflow_graph"]["nodes"][0]["component_id"] == "tool.calculator"

    # Insufficient budget (max_model_calls=0 on LLM query)
    tight_resp = client.post(
        "/api/v1/infer",
        json={"query": "What is the capital of France?", "max_model_calls": 0},
    )
    assert tight_resp.status_code == 200
    tight_body = tight_resp.json()
    assert tight_body["execution_status"] == "budget_exhausted"
    assert tight_body["confidence"]["level"] == "unverified"


def test_infer_bounded_escalation_and_insufficient_evidence() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        url = str(request.url)
        if "gemini-3.5-flash-lite" in url:
            # Return invalid JSON to trigger structured_json verification failure -> escalation
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "not valid json"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "totalTokenCount": 13},
                },
            )
        if call_count == 2:
            # Advanced escalation returns valid JSON
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": '{"answer": "ok"}'}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 5, "totalTokenCount": 30},
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "PASS: Valid JSON."}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4, "totalTokenCount": 20},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)

    resp = client.post(
        "/api/v1/infer",
        json={
            "query": "Return a JSON summary of NeuroRoute.",
            "optimization_preference": "cost_efficiency",
            "require_structured_output": True,
            "max_escalations": 1,
        },
    )
    assert resp.status_code == 200
    assert "test-gemini-secret-never-leak" not in resp.text
    data = resp.json()
    assert len(data["escalation_events"]) == 1
    assert data["escalation_events"][0]["succeeded"] is True
    assert data["workflow_graph"]["revision"] == 1
    assert data["final_answer"] == '{"answer": "ok"}'

    # Insufficient evidence on missing document corpus
    insuff = client.post(
        "/api/v1/infer",
        json={"query": "According to the uploaded document, what is the budget?", "max_escalations": 0},
    )
    assert insuff.status_code == 200
    assert insuff.json()["execution_status"] == "insufficient_evidence"


def test_historical_feedback_routing_optimizer_shifts_preference() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Paris"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 1, "totalTokenCount": 9},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)
    optimizer = app.state.routing_optimizer

    # Generate 5 runs on lightweight and mark them incorrect
    for _ in range(5):
        r = client.post("/api/v1/infer", json={"query": "What is the capital of France?"}).json()
        fb = client.post("/api/v1/feedback", json={"run_id": r["run_id"], "is_correct": False})
        assert fb.status_code == 200

    # Generate 5 runs on advanced (reliability) and mark them correct
    for _ in range(5):
        r = client.post(
            "/api/v1/infer",
            json={"query": "What is the capital of France?", "optimization_preference": "reliability"},
        ).json()
        client.post("/api/v1/feedback", json={"run_id": r["run_id"], "is_correct": True})

    chosen, reason = optimizer.select_preferred_model_component(
        capability_key="trivial_lookup",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    assert chosen == "model.advanced"
    assert "Historical optimizer selected" in reason

    policy_resp = client.get("/api/v1/routing/policy")
    assert policy_resp.status_code == 200
    assert policy_resp.json()["min_sample_threshold"] == 5
    assert len(policy_resp.json()["stats"]) >= 2


def test_simple_factual_unverified_single_call_and_duplicate_feedback() -> None:
    call_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Paris"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 1, "totalTokenCount": 9},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)
    result = client.post(
        "/api/v1/infer",
        json={"query": "What is the capital of France?", "optimization_preference": "balanced"},
    )
    assert result.status_code == 200
    body = result.json()
    assert call_count == 1
    assert body["model_calls"] == 1
    assert body["escalation_events"] == []
    assert body["assurance_state"] == "unverified"

    first = client.post("/api/v1/feedback", json={"run_id": body["run_id"], "is_correct": True})
    duplicate = client.post("/api/v1/feedback", json={"run_id": body["run_id"], "is_correct": False})
    assert first.status_code == 200
    assert duplicate.status_code == 409


def test_lightweight_server_error_escalates_once_but_rate_limit_does_not() -> None:
    server_error_calls = 0

    def server_handler(request: httpx.Request) -> httpx.Response:
        nonlocal server_error_calls
        server_error_calls += 1
        if "gemini-3.5-flash-lite" in str(request.url):
            return httpx.Response(500, json={"error": {"message": "temporary failure"}})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Recovered answer"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3, "totalTokenCount": 15},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(server_handler))
    client = TestClient(app)
    body = client.post("/api/v1/infer", json={"query": "Explain this briefly."}).json()
    assert server_error_calls >= 2
    assert len(body["escalation_events"]) == 1
    assert body["final_answer"] == "Recovered answer"

    def quota_handler(request: httpx.Request) -> httpx.Response:
        if "gemini-3.5-flash-lite" in str(request.url):
            return httpx.Response(429, json={"error": {"message": "quota exhausted"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "unused"}]}}]})

    quota_app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(quota_handler))
    quota_client = TestClient(quota_app)
    quota_body = quota_client.post(
        "/api/v1/infer",
        json={"query": "What is the capital of France?", "optimization_preference": "balanced"},
    ).json()
    assert quota_body["execution_status"] == "failed"
    assert quota_body["escalation_events"] == []
    assert quota_body["error_category"] == "rate_limited"


def test_provider_outage_blocks_same_provider_escalation_but_allows_independent_fallback() -> None:
    # 1. Same-provider DNS/network failure (ConnectError) blocks wasted same-provider escalation
    same_provider_calls = 0

    def outage_handler(request: httpx.Request) -> httpx.Response:
        nonlocal same_provider_calls
        same_provider_calls += 1
        raise httpx.ConnectError("DNS lookup failed", request=request)

    outage_app = create_app(
        settings=_gemini_settings(neuroroute_max_transient_retries=0),
        transport=httpx.MockTransport(outage_handler),
    )
    outage_client = TestClient(outage_app)
    res = outage_client.post(
        "/api/v1/infer",
        json={"query": "What is the capital of France?", "optimization_preference": "balanced"},
    ).json()
    assert same_provider_calls == 1
    assert res["execution_status"] == "failed"
    assert res["escalation_events"] == []
    assert res["error_category"] == "unreachable"
    assert "ConnectError" in (res["error_message"] or "")
    assert res["termination_reason_code"] == "provider_unavailable"

    # Deterministic calculator still succeeds offline with 0 model calls
    calc_res = outage_client.post("/api/v1/infer", json={"query": "Calculate 247 * 36"}).json()
    assert calc_res["final_answer"] == "8892"
    assert calc_res["model_calls"] == 0
    assert calc_res["execution_status"] == "completed"

    # 2. Auth failure on Gemini permits fallback to an already configured independent provider
    def hybrid_handler(request: httpx.Request) -> httpx.Response:
        if "generativelanguage.googleapis.com" in str(request.url):
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Independent fallback answer"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
            },
        )

    hybrid_app = create_app(
        settings=_gemini_settings(
            neuroroute_advanced_provider="openai_compatible",
            neuroroute_advanced_model_id="llama-3.3-70b-versatile",
            neuroroute_advanced_base_url="https://api.groq.com/openai/v1",
            neuroroute_advanced_api_key_env="GROQ_API_KEY",
            groq_api_key="test-groq-key",
        ),
        transport=httpx.MockTransport(hybrid_handler),
    )
    hybrid_client = TestClient(hybrid_app)
    hybrid_res = hybrid_client.post(
        "/api/v1/infer",
        json={"query": "What is the capital of France?", "optimization_preference": "balanced"},
    ).json()
    assert hybrid_res["execution_status"] == "completed"
    assert hybrid_res["final_answer"] == "Independent fallback answer"
    assert len(hybrid_res["escalation_events"]) == 1
    assert hybrid_res["escalation_events"][0]["succeeded"] is True
    assert not any(
        node["component_id"] == "model.verifier" and node["status"] == "completed"
        for node in hybrid_res["workflow_graph"]["nodes"]
    )
