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


def test_phase6a_task_aware_stopping_and_retrieval_without_redundant_verifier() -> None:
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        payload = _json.loads(request.content.decode("utf-8"))
        calls.append({"url": str(request.url), "payload": payload})
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "PASS: Grounded."}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 4, "totalTokenCount": 16},
                },
            )
        if "json" in user_text.lower() or "systemInstruction" in payload:
            # First lightweight call returns fenced JSON; escalated advanced returns clean raw JSON
            text = (
                '```json\n{"status":"ready","count":2}\n```'
                if "gemini-3.5-flash-lite" in str(request.url)
                else '{"status":"ready","count":2}'
            )
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 8, "totalTokenCount": 23},
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "The orbital battery swap interval is every 45 cycles."}]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 25, "candidatesTokenCount": 12, "totalTokenCount": 37},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)

    # 1. Pure arithmetic with explicit "exact" keyword still stops at tool.calculator (0 model calls)
    math_res = client.post("/api/v1/infer", json={"query": "Calculate the exact value of 19 * 43"}).json()
    assert math_res["final_answer"] == "817"
    assert math_res["model_calls"] == 0
    assert math_res["assurance_state"] == "verified"
    assert calls == []

    # 2. Single-hop document lookup executes retrieve_1 -> synth_1 (lightweight) in 1 call with 0 escalations
    up = client.post(
        "/api/v1/documents/upload",
        files={
            "file": (
                "orbital_bulletin.txt",
                b"Orbital Telemetry Bulletin: The backup battery swap interval is 45 cycles for active pods.",
                "text/plain",
            )
        },
    ).json()
    doc_res = client.post(
        "/api/v1/infer",
        json={
            "query": "According to the uploaded telemetry bulletin, what is the backup battery swap interval?",
            "document_ids": [up["document_id"]],
            "optimization_preference": "balanced",
        },
    ).json()
    assert doc_res["execution_status"] == "completed"
    assert doc_res["model_calls"] == 1
    assert doc_res["escalation_events"] == []
    assert [n["component_id"] for n in doc_res["workflow_graph"]["nodes"]] == [
        "tool.tfidf_retriever",
        "model.lightweight",
    ]
    assert len(calls) == 1

    # 3. Markdown-fenced JSON is rejected strictly and escalates to advanced WITHOUT calling verifier
    calls.clear()
    json_esc = client.post(
        "/api/v1/infer",
        json={
            "query": "Return valid JSON with keys status and count.",
            "optimization_preference": "balanced",
            "require_structured_output": True,
        },
    ).json()
    assert json_esc["execution_status"] == "completed"
    assert json_esc["final_answer"] == '{"status":"ready","count":2}'
    assert json_esc["model_calls"] == 2
    assert len(json_esc["escalation_events"]) == 1
    assert "systemInstruction" in calls[0]["payload"]
    assert not any(n["component_id"] == "model.verifier" for n in json_esc["workflow_graph"]["nodes"])

    # 4. Raw valid JSON on first call stops immediately at 1 lightweight call with 0 escalations
    calls.clear()
    app_ok = create_app(
        settings=_gemini_settings(
            neuroroute_lightweight_model_id="gemini-3-flash-preview",
        ),
        transport=httpx.MockTransport(handler),
    )
    raw_json_res = TestClient(app_ok).post(
        "/api/v1/infer",
        json={
            "query": "Return valid JSON with keys status and count.",
            "optimization_preference": "balanced",
            "require_structured_output": True,
        },
    ).json()
    assert raw_json_res["model_calls"] == 1
    assert raw_json_res["escalation_events"] == []
    assert any(c["check_name"] == "structured_json_syntax" and c["passed"] is True for c in raw_json_res["verification_results"])


def test_phase6a_preserves_verifier_for_reliability_and_reuses_valid_synthesis() -> None:
    request_urls: list[str] = []
    verifier_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal verifier_attempts
        import json as _json

        request_urls.append(str(request.url))
        payload = _json.loads(request.content.decode("utf-8"))
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            verifier_attempts += 1
            if verifier_attempts == 1:
                return httpx.Response(503, text="verifier overloaded")
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "PASS: Valid reasoning."}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 5, "totalTokenCount": 25},
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Caching cuts tail latency by avoiding repeated slow lookups."}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 11, "totalTokenCount": 29},
            },
        )

    app = create_app(
        settings=_gemini_settings(neuroroute_max_transient_retries=0),
        transport=httpx.MockTransport(handler),
    )
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Explain why response caching reduces tail latency step by step.",
            "optimization_preference": "reliability",
            "max_escalations": 2,
        },
    ).json()
    assert res["execution_status"] == "completed"
    # synth_1 (1 call) + verify_1 failed (1 call) + reused synth_1 -> verify_esc_1 succeeded (1 call) = 3 calls
    assert res["model_calls"] == 3
    assert len(res["escalation_events"]) == 1
    assert "Reused completed synth_1" in res["escalation_events"][0]["action_taken"]
    synth_nodes = [n for n in res["workflow_graph"]["nodes"] if n["node_id"].startswith("synth")]
    assert len(synth_nodes) == 1
    assert synth_nodes[0]["status"] == "completed"


def test_phase6a_deduplicates_chunks_and_distinguishes_optimization_modes() -> None:
    from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
    from app.engine.executor import _compose_model_prompt
    from app.schemas.infer import InferRequest, WorkflowNodeSpec

    app = create_app(settings=_gemini_settings())
    planner = app.state.orchestrator._planner
    analysis = analyze_request_complexity(
        ComplexityAnalysisInput(
            query="According to the uploaded report, analyze the outage cause and trade-off.",
            available_document_count=1,
        )
    )

    graphs = {
        pref: planner.plan_initial_graph(
            request=InferRequest(query=analysis.query, optimization_preference=pref, max_model_calls=4),
            analysis=analysis,
        )
        for pref in ("speed", "cost_efficiency", "balanced", "reliability")
    }
    assert any(n.component_id == "model.lightweight" for n in graphs["speed"].nodes)
    assert any(n.component_id == "model.advanced" for n in graphs["reliability"].nodes)
    assert not any(n.component_id == "model.verifier" for n in graphs["speed"].nodes)
    assert not any(n.component_id == "model.verifier" for n in graphs["cost_efficiency"].nodes)
    assert any(n.component_id == "model.verifier" for n in graphs["reliability"].nodes)

    top_ks = {
        pref: next(n.input_params["top_k"] for n in g.nodes if n.component_id == "tool.tfidf_retriever")
        for pref, g in graphs.items()
    }
    assert top_ks["speed"] < top_ks["cost_efficiency"] < top_ks["balanced"] < top_ks["reliability"]

    # Deduplicate overlapping chunks across multiple retrieve dependencies
    composed = _compose_model_prompt(
        "What is the quota?",
        WorkflowNodeSpec(
            node_id="synth_1",
            component_id="model.lightweight",
            dependencies=["retrieve_1", "retrieve_esc_1"],
        ),
        {
            "retrieve_1": {
                "hits": [
                    {
                        "document_id": "d1",
                        "chunk_id": "c1",
                        "page_number": 1,
                        "score": 0.8,
                        "excerpt": "Duplicate passage alpha.",
                    }
                ]
            },
            "retrieve_esc_1": {
                "hits": [
                    {
                        "document_id": "d1",
                        "chunk_id": "c1",
                        "page_number": 1,
                        "score": 0.8,
                        "excerpt": "Duplicate passage alpha.",
                    },
                    {
                        "document_id": "d1",
                        "chunk_id": "c2",
                        "page_number": 2,
                        "score": 0.5,
                        "excerpt": "Distinct passage beta.",
                    },
                ]
            },
        },
    )
    assert composed["prompt"].count("Duplicate passage alpha.") == 1
    assert "Distinct passage beta." in composed["prompt"]


def test_infer_rejects_empty_and_whitespace_queries_without_invoking_provider() -> None:
    provider_calls = 0

    def spy_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(200, json={"candidates": []})

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(spy_handler))
    client = TestClient(app)

    for blank_query in ("", " ", "   ", "\t\n ", "\r\n\t "):
        resp = client.post("/api/v1/infer", json={"query": blank_query})
        assert resp.status_code == 422

    assert provider_calls == 0

    valid_math = client.post("/api/v1/infer", json={"query": "Calculate 247 * 36"})
    assert valid_math.status_code == 200
    assert valid_math.json()["final_answer"] == "8892"
    assert valid_math.json()["model_calls"] == 0
    assert provider_calls == 0
