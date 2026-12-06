"""Unit and integration tests for Priority 1 (MAX_TOKENS truncation recovery) and Priority 2 (failure-aware escalation matrix)."""

from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.engine.dag import adapt_budget_for_truncation, allocate_output_budget, select_reasoning_effort
from app.engine.estimator import ComplexityAnalysisInput, analyze_request_complexity
from app.engine.stopping import (
    FAILURE_RECOVERY_MATRIX,
    classify_failure_category,
    determine_assurance_state,
    resolve_failure_recovery_policy,
)
from app.main import create_app


def _gemini_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "neuroroute_database_url": "sqlite:///:memory:",
        "neuroroute_lightweight_provider": "gemini",
        "neuroroute_lightweight_model_id": "gemini-3.5-flash-lite",
        "neuroroute_lightweight_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_lightweight_api_key_env": "GEMINI_API_KEY",
        "neuroroute_advanced_provider": "gemini",
        "neuroroute_advanced_model_id": "gemini-3-flash-preview",
        "neuroroute_advanced_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_advanced_api_key_env": "GEMINI_API_KEY",
        "neuroroute_vision_provider": "gemini",
        "neuroroute_vision_model_id": "gemini-3.5-flash-lite",
        "neuroroute_vision_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_vision_api_key_env": "GEMINI_API_KEY",
        "neuroroute_verifier_provider": "gemini",
        "neuroroute_verifier_model_id": "gemini-3-flash-preview",
        "neuroroute_verifier_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "neuroroute_verifier_api_key_env": "GEMINI_API_KEY",
        "gemini_api_key": "test-gemini-secret-never-leak",
        "neuroroute_max_transient_retries": 0,
        "neuroroute_retry_backoff_seconds": 0.0,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def test_p1_1_initial_max_tokens_recovers_with_higher_budget_and_lower_reasoning() -> None:
    observed_calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        gen_cfg = payload.get("generationConfig", {})
        thinking = (gen_cfg.get("thinkingConfig") or {}).get("thinkingLevel")
        max_out = gen_cfg.get("maxOutputTokens")
        observed_calls.append(
            {
                "url": str(request.url),
                "maxOutputTokens": max_out,
                "thinkingLevel": thinking,
            }
        )
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "PASS: Complete answer."}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 5, "totalTokenCount": 25},
                },
            )
        if len(observed_calls) == 1:
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Step 1: Let us think..."}]}, "finishReason": "MAX_TOKENS"}],
                    "usageMetadata": {
                        "promptTokenCount": 24,
                        "candidatesTokenCount": 4,
                        "thoughtsTokenCount": 480,
                        "totalTokenCount": 508,
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "NeuroRoute dynamically builds validated DAGs."}]}, "finishReason": "STOP"}],
                "usageMetadata": {
                    "promptTokenCount": 24,
                    "candidatesTokenCount": 14,
                    "thoughtsTokenCount": 40,
                    "totalTokenCount": 78,
                },
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Compare monolithic inference vs adaptive DAG orchestration with trade-offs.",
            "optimization_preference": "balanced",
            "max_escalations": 2,
        },
    ).json()

    assert res["execution_status"] == "completed"
    assert res["final_answer"] == "NeuroRoute dynamically builds validated DAGs."
    assert len(res["escalation_events"]) == 1
    assert res["escalation_events"][0]["failure_category"] == "truncated_response"
    assert res["escalation_events"][0]["succeeded"] is True
    assert len(res["strategy_transitions"]) == 1
    transition = res["strategy_transitions"][0]
    assert transition["failure_category"] == "truncated_response"
    assert transition["outcome"] == "succeeded"
    assert observed_calls[1]["maxOutputTokens"] > observed_calls[0]["maxOutputTokens"]
    assert observed_calls[1]["thinkingLevel"] != "high"


def test_p1_2_repeated_truncation_stops_cleanly_at_max_escalations() -> None:
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        gen_cfg = payload.get("generationConfig", {})
        calls.append(
            {
                "maxOutputTokens": gen_cfg.get("maxOutputTokens"),
                "thinkingLevel": (gen_cfg.get("thinkingConfig") or {}).get("thinkingLevel"),
            }
        )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Incomplete partial output..."}]}, "finishReason": "MAX_TOKENS"}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 4, "thoughtsTokenCount": 250, "totalTokenCount": 274},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Design and compare distributed multi-agent DAG schedulers with examples.",
            "optimization_preference": "reliability",
            "max_escalations": 2,
            "max_model_calls": 6,
            "max_token_budget": 10000,
        },
    ).json()

    assert res["execution_status"] == "failed"
    assert res["final_answer"] is None
    assert res["error_category"] == "truncated_response"
    assert res["termination_reason_code"] == "truncated_output_unrecovered"
    assert res["assurance_state"] == "failed"
    assert res["budget_usage"]["used_escalations"] == 2
    assert len(res["escalation_events"]) == 2
    assert all(ev["succeeded"] is False for ev in res["escalation_events"])
    assert len(calls) == 3  # initial + 2 bounded escalations
    # Confirm strategies progressed without duplicates
    configs = [(c["maxOutputTokens"], c["thinkingLevel"]) for c in calls]
    assert len(set(configs)) == 3


def test_p1_3_tight_remaining_token_budget_halts_instead_of_repeating_strategy() -> None:
    calls: list[tuple[object, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        gen_cfg = payload.get("generationConfig", {})
        calls.append(
            (
                gen_cfg.get("maxOutputTokens"),
                (gen_cfg.get("thinkingConfig") or {}).get("thinkingLevel"),
            )
        )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "cut off"}]}, "finishReason": "MAX_TOKENS"}],
                "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 5, "totalTokenCount": 125},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    # max_token_budget=160 -> remaining=35 (<160 initial allocation!), speed uses effort='minimal' so cannot reduce effort or expand max_tokens
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Summarize distributed consensus briefly.",
            "optimization_preference": "speed",
            "max_escalations": 2,
            "max_token_budget": 160,
        },
    ).json()

    assert res["execution_status"] == "failed"
    assert len(calls) == 1
    assert res["escalation_events"] == []
    assert res["error_category"] == "truncated_response"


def test_p1_4_never_repeats_identical_config_on_same_slot() -> None:
    # Verify unit helper refuses no-op adaptation when tokens capped & effort already minimal
    tokens, effort, changed, _note = adapt_budget_for_truncation(
        previous_max_tokens=1024,
        previous_reasoning_effort="minimal",
        remaining_token_budget=900,
        role="synth",
        provider="gemini",
        model_id="gemini-3-flash-preview",
    )
    assert changed is False
    assert effort == "minimal"
    assert tokens == 900

    # When effort can step down or tokens can expand, changed is True and config differs
    tokens2, effort2, changed2, _ = adapt_budget_for_truncation(
        previous_max_tokens=512,
        previous_reasoning_effort="medium",
        remaining_token_budget=4000,
        role="synth",
        provider="gemini",
        model_id="gemini-3-flash-preview",
    )
    assert changed2 is True
    assert effort2 == "low"
    assert tokens2 >= 1024


def test_p1_5_thinking_overhead_reserves_generous_budget_on_reasoning_models() -> None:
    analysis = analyze_request_complexity(
        ComplexityAnalysisInput(
            query="Analyze the trade-offs between centralized queues and decentralized DAG scheduling step by step."
        )
    )
    effort_balanced = select_reasoning_effort(analysis=analysis, preference="balanced", role="synth")
    budget_thinking = allocate_output_budget(
        analysis=analysis,
        preference="balanced",
        role="synth",
        max_token_budget=8000,
        provider="gemini",
        model_id="gemini-3-flash-preview",
        reasoning_effort=effort_balanced,
    )
    budget_lite = allocate_output_budget(
        analysis=analysis,
        preference="balanced",
        role="synth",
        max_token_budget=8000,
        provider="gemini",
        model_id="gemini-3.5-flash-lite",
        reasoning_effort=effort_balanced,
    )
    assert effort_balanced in {"low", "medium"}
    assert budget_thinking > budget_lite
    assert budget_thinking >= 896  # Significantly above old 512 ceiling


def test_p1_6_content_filter_terminates_without_retry() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Filtered"}]}, "finishReason": "SAFETY"}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 1, "totalTokenCount": 13},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={"query": "Explain why safety policies exist.", "optimization_preference": "balanced", "max_escalations": 2},
    ).json()

    assert calls == 1
    assert res["escalation_events"] == []
    assert res["execution_status"] == "failed"
    assert res["error_category"] == "content_filtered"
    assert res["termination_reason_code"] == "content_filtered"


def test_p1_7_truncated_output_never_marked_verified_or_completed() -> None:
    # 1. Pure stopping unit assertion even if deterministic arithmetic existed
    assurance = determine_assurance_state(
        final_answer="partial 144",
        verifications=[],
        missing_evidence=[],
        has_active_truncation=True,
    )
    assert assurance != "verified"
    assert assurance == "unverified"

    # 2. Live orchestrator path where verifier keeps hitting MAX_TOKENS on remaining budget
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Checking..."}]}, "finishReason": "MAX_TOKENS"}],
                    "usageMetadata": {"promptTokenCount": 15, "candidatesTokenCount": 2, "thoughtsTokenCount": 90, "totalTokenCount": 107},
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Caching prevents repetitive slow queries."}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 9, "totalTokenCount": 27},
            },
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Explain why response caching reduces tail latency step by step.",
            "optimization_preference": "reliability",
            "max_escalations": 1,
        },
    ).json()
    assert res["execution_status"] == "partial"
    assert res["assurance_state"] == "unverified"
    assert res["answer_assurance"] == "unverified"
    assert res["termination_reason_code"] == "partial_truncated_verification"


def test_p2_failure_recovery_matrix_covers_all_10_categories_and_reuses_tools() -> None:
    expected_categories = {
        "truncated_response",
        "invalid_json",
        "missing_document_evidence",
        "low_confidence",
        "unsupported_modality",
        "timeout",
        "auth_error",
        "rate_limited",
        "invalid_input",
        "budget_exhausted",
    }
    assert expected_categories.issubset(set(FAILURE_RECOVERY_MATRIX.keys()))
    assert resolve_failure_recovery_policy("unsupported_modality").halt_immediately is True
    assert resolve_failure_recovery_policy("invalid_input").recoverable is False
    assert resolve_failure_recovery_policy("auth_error").requires_independent_provider is True
    assert resolve_failure_recovery_policy("rate_limited").requires_independent_provider is True

    assert (
        classify_failure_category(
            stopping_reason_code="missing_final_answer",
            error_categories=["timeout"],
            verifications=[],
            missing_evidence=[],
        )
        == "timeout"
    )

    # Verify intermediate calculator output is reused cleanly across MAX_TOKENS escalation without re-running calc
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "PASS: Correct."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3, "totalTokenCount": 15}},
            )
        if "gemini-3.5-flash-lite" in str(request.url):
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "partial"}]}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 1, "totalTokenCount": 11}},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "247 * 36 equals 8892 for budget planning."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 9, "totalTokenCount": 23}},
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Calculate 247 * 36 and explain how to allocate the resulting engineering hours step by step.",
            "optimization_preference": "speed",
            "max_escalations": 2,
        },
    ).json()
    assert res["execution_status"] == "completed"
    calc_nodes = [n for n in res["workflow_graph"]["nodes"] if n["node_id"].startswith("calc")]
    assert len(calc_nodes) == 1  # Executed once and reused
    assert res["escalation_events"][0]["reused_node_ids"] == ["calc_1"]
    assert res["strategy_transitions"][0]["reused_node_ids"] == ["calc_1"]


def test_p2_zero_division_invalid_input_and_unsupported_modality_halt_cleanly() -> None:
    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(lambda _r: httpx.Response(500)))
    client = TestClient(app)

    # Corrupted base64 payload fails vision validation with invalid_input -> halts cleanly with 0 model calls/escalations
    bad_img = client.post(
        "/api/v1/infer",
        json={
            "query": "Describe this corrupted image.",
            "image_base64": "not-valid-base64!!!",
            "max_escalations": 2,
        },
    ).json()
    assert bad_img["execution_status"] == "failed"
    assert bad_img["error_category"] == "invalid_input"
    assert bad_img["termination_reason_code"] == "invalid_input"
    assert bad_img["escalation_events"] == []
    assert bad_img["budget_usage"]["http_attempts"] == 0

    # Unsupported modality policy terminates immediately without futile text-only escalation
    policy = resolve_failure_recovery_policy("unsupported_modality")
    assert policy.recoverable is False
    assert policy.halt_immediately is True

    import base64

    gif_b64 = base64.b64encode(b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;").decode("ascii")
    gif_res = client.post(
        "/api/v1/infer",
        json={
            "query": "Describe this animated diagram.",
            "image_base64": gif_b64,
            "image_content_type": "image/gif",
            "max_escalations": 2,
        },
    ).json()
    assert gif_res["execution_status"] == "failed"
    assert gif_res["error_category"] == "unsupported_modality"
    assert gif_res["termination_reason_code"] == "unsupported_modality"
    assert gif_res["escalation_events"] == []
    assert gif_res["budget_usage"]["http_attempts"] == 0


def test_p2_low_confidence_on_advanced_slot_escalates_with_verifier_critique() -> None:
    seen_synth_prompts: list[str] = []
    synth_calls = 0
    verify_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal synth_calls, verify_calls
        payload = json.loads(request.content.decode("utf-8"))
        user_text = payload["contents"][-1]["parts"][0]["text"]
        if "verify whether the candidate answer" in user_text.lower():
            verify_calls += 1
            verdict = (
                "FAIL: Missing concrete circuit-breaker threshold."
                if verify_calls == 1
                else "PASS: Circuit-breaker threshold and fallback path addressed."
            )
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": verdict}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 8, "totalTokenCount": 22}},
            )
        synth_calls += 1
        sys_parts = (payload.get("systemInstruction") or {}).get("parts") or []
        sys_text = " ".join(part.get("text", "") for part in sys_parts if isinstance(part, dict))
        seen_synth_prompts.append(f"{sys_text}\n{user_text}")
        answer = (
            "Use bounded retries with jitter."
            if synth_calls == 1
            else "Use bounded retries with jitter plus an explicit 50% error-rate circuit breaker and cached fallback."
        )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": answer}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 16, "totalTokenCount": 34}},
        )

    app = create_app(settings=_gemini_settings(), transport=httpx.MockTransport(handler))
    res = TestClient(app).post(
        "/api/v1/infer",
        json={
            "query": "Design a fault-tolerant distributed inference gateway architecture comparing circuit breaking, bounded escalation, and failover.",
            "optimization_preference": "reliability",
            "max_escalations": 2,
        },
    ).json()

    assert res["execution_status"] == "completed"
    assert res["assurance_state"] == "unverified"
    assert any(
        check["check_type"] == "heuristic_model" and check["passed"] is True
        for check in res["verification_results"]
    )
    assert len(res["escalation_events"]) == 1
    assert res["escalation_events"][0]["succeeded"] is True
    assert "verifier" in (res["escalation_events"][0]["new_strategy"] or "").lower()
    assert len(seen_synth_prompts) == 2
    assert "address prior verification critique" in seen_synth_prompts[1].lower()
    assert "circuit-breaker threshold" in seen_synth_prompts[1].lower()
