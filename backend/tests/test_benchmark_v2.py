"""Tests for Priority 6 upgraded_v2 11-category dataset, 11 metrics, provider-free dry run, and v1 preservation."""

from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.benchmark.v2 import (
    UPGRADED_V2_CATEGORIES,
    UpgradedCaseObservation,
    grade_v2_case,
    load_v2_dataset,
    summarize_v2_observations,
)
from app.core.config import Settings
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
        neuroroute_vision_provider="gemini",
        neuroroute_vision_model_id="gemini-3.5-flash-lite",
        neuroroute_vision_base_url="https://generativelanguage.googleapis.com/v1beta",
        neuroroute_vision_api_key_env="GEMINI_API_KEY",
        neuroroute_verifier_provider="gemini",
        neuroroute_verifier_model_id="gemini-3-flash-preview",
        neuroroute_verifier_base_url="https://generativelanguage.googleapis.com/v1beta",
        neuroroute_verifier_api_key_env="GEMINI_API_KEY",
        neuroroute_retry_backoff_seconds=0.0,
        neuroroute_max_transient_retries=0,
    )


def test_p6_v2_dataset_validates_all_11_categories_and_preserves_v1(tmp_path) -> None:
    dataset = load_v2_dataset()
    assert dataset.dataset_id == "neuroroute-upgraded-v2"
    assert dataset.version == "2.0.0"
    assert len(dataset.cases) == 22
    categories = {c.category for c in dataset.cases}
    assert categories == set(UPGRADED_V2_CATEGORIES)

    provider_calls = 0

    def fail_if_called(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(500)

    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'bench.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(fail_if_called))
    client = TestClient(app)

    # 1. Existing v1 endpoint completely untouched ({6, 20})
    v1 = client.get("/api/v1/benchmarks/datasets").json()
    assert {item["case_count"] for item in v1} == {6, 20}

    # 2. v2 metadata & provider-free dry-run endpoints make 0 provider requests
    v2_meta = client.get("/api/v1/benchmarks/v2/dataset").json()
    assert v2_meta["case_count"] == 22
    assert v2_meta["preserves_v1_suites"] is True

    dry_run = client.post("/api/v1/benchmarks/v2/dry-run?optimization_preference=balanced").json()
    assert dry_run["no_provider_requests_made"] is True
    assert dry_run["case_count"] == 22
    assert dry_run["execution_pairs"] == 66
    assert dry_run["estimated_text_subset_calls_saved_vs_fixed_advanced"] >= 2
    dry_run_speed = client.post("/api/v1/benchmarks/v2/dry-run?optimization_preference=speed").json()
    assert dry_run_speed["estimated_adaptive_calls_saved_vs_fixed_advanced"] >= 2
    adaptive_plan = next(p for p in dry_run["pipelines"] if p["pipeline"] == "adaptive")
    assert adaptive_plan["deterministic_zero_call_cases"] >= 6  # 4 math + 2 budget=0
    assert provider_calls == 0


def test_p6_offline_mocked_v2_comparison_and_11_metrics(tmp_path) -> None:
    dataset = load_v2_dataset()
    trunc_seen: set[str] = set()

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        user_text = payload["contents"][-1]["parts"][0]["text"]
        query_line = next(
            (
                line.split(":", 1)[1].strip()
                for line in user_text.splitlines()
                if line.lower().startswith(("user question:", "query:"))
            ),
            user_text,
        )
        lower = query_line.lower()
        is_lite = "gemini-3.5-flash-lite" in str(request.url)

        if "verify whether the candidate answer" in user_text.lower():
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "PASS: Grounded."}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 4, "totalTokenCount": 18}},
            )
        if "capital of portugal" in lower:
            text = "Lisbon"
        elif "chemical symbol for silver" in lower:
            text = "Ag"
        elif "inspection interval" in lower:
            text = "The inspection interval is every 90 days."
        elif "reading room close" in lower:
            text = "It closes at 6:00 pm on weekdays."
        elif "overtime hourly wage" in lower or "wi-fi password" in lower:
            text = "Insufficient evidence found in the provided documents to answer reliably."
        elif "service kits" in lower:
            text = "24 service kits are needed per scheduled teams."
        elif "how many cells" in lower:
            text = "70 cells are available across 5 racks."
        elif '"route":"calculator"' in lower or '"route": "calculator"' in lower:
            text = '{"route":"calculator","requires_model":false}' if not is_lite else '```json\n{"route":"calculator","requires_model":false}\n```'
        elif '"status" and "retries"' in lower or 'status "ready"' in lower:
            text = '{"status":"ready","retries":0}' if not is_lite else '```json\n{"status":"ready","retries":0}\n```'
        elif "monolithic inference" in lower or "response caching" in lower:
            key = "mono" if "monolithic inference" in lower else "cache"
            if key not in trunc_seen:
                trunc_seen.add(key)
                return httpx.Response(
                    200,
                    json={"candidates": [{"content": {"parts": [{"text": "Thinking..."}]}, "finishReason": "MAX_TOKENS"}], "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 2, "thoughtsTokenCount": 250, "totalTokenCount": 272}},
                )
            text = "Adaptive DAG orchestration uses caching, low latency routing, invalidation safeguards, and bounded escalation."
        elif "shape and its color" in lower:
            text = "red triangle and blue circle"
        elif "difference between 10 and 25" in lower:
            text = "The difference is 15."
        elif "$50 per seat" in lower:
            text = "The total cost is 150."
        else:
            text = "Insufficient evidence found in the provided documents to answer reliably."

        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 10, "thoughtsTokenCount": 12 if not is_lite else 0, "totalTokenCount": 40 if not is_lite else 28},
            },
        )

    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'bench2.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(handler))
    client = TestClient(app)

    # Upload all local v2 documents once
    uploaded_ids: dict[str, str] = {}
    v2_root = load_v2_dataset  # resolved path anchor
    from pathlib import Path
    root_dir = Path(__file__).resolve().parents[1] / "benchmarks" / "v2"
    for case in dataset.cases:
        for rel in case.documents:
            if rel not in uploaded_ids:
                content = (root_dir / rel).read_bytes()
                up = client.post("/api/v1/documents/upload", files={"file": (Path(rel).name, content, "text/plain")}).json()
                uploaded_ids[rel] = up["document_id"]

    # Execute adaptive across all 22 v2 cases + compare vs simulated fixed_advanced counts
    adaptive_obs: list[UpgradedCaseObservation] = []
    for case in dataset.cases:
        req_body: dict[str, object] = {
            "query": case.query,
            "optimization_preference": "balanced",
            "max_escalations": 2,
        }
        if case.documents:
            req_body["document_ids"] = [uploaded_ids[r] for r in case.documents]
        if case.image:
            import base64
            req_body["image_base64"] = base64.b64encode((root_dir / case.image).read_bytes()).decode("ascii")
            req_body["image_content_type"] = "image/png"
        if case.require_structured_output:
            req_body["require_structured_output"] = True
        if case.override_max_model_calls is not None:
            req_body["max_model_calls"] = case.override_max_model_calls

        res = client.post("/api/v1/infer", json=req_body).json()
        nodes = res["workflow_graph"]["nodes"]
        offloaded = (
            res["model_calls"] == 0
            and any(n["component_id"] == "tool.calculator" and n["status"] == "completed" for n in nodes)
        )
        trunc_occurred = any(
            ev.get("failure_category") == "truncated_response"
            for ev in res.get("escalation_events", [])
        ) or res.get("error_category") == "truncated_response"
        trunc_recovered = trunc_occurred and res["execution_status"] == "completed"
        evidence = [c["excerpt"] for c in res.get("evidence_citations", [])]
        correct = grade_v2_case(
            case,
            execution_status=res["execution_status"],
            answer=res["final_answer"],
            evidence=evidence,
            offloaded_to_calculator=offloaded,
        )
        adaptive_obs.append(
            UpgradedCaseObservation(
                case_id=case.case_id,
                category=case.category,
                pipeline="adaptive",
                execution_status=res["execution_status"],
                answer=res["final_answer"],
                correct=correct,
                offloaded_to_calculator=offloaded,
                should_offload_to_calculator=bool(case.expected_offload),
                truncation_occurred=trunc_occurred,
                truncation_recovered=trunc_recovered,
                latency_ms=res["total_latency_ms"],
                model_calls=res["model_calls"],
                prompt_tokens=res["prompt_tokens"],
                completion_tokens=res["completion_tokens"],
                thinking_tokens=res["thinking_tokens"],
                total_tokens=res["total_tokens"],
                cost_status=res["cost_status"],
            )
        )

    metrics = summarize_v2_observations(
        pipeline="adaptive",
        observations=adaptive_obs,
        fixed_advanced_model_calls=20,
    )
    assert metrics.case_count == 22
    assert metrics.overall_pass_rate >= 0.95
    assert metrics.deterministic_offload_rate == 1.0
    assert metrics.false_offload_rate == 0.0
    assert metrics.false_negative_offload_rate == 0.0
    assert metrics.truncation_occurrence_rate > 0.0
    assert metrics.truncation_recovery_success_rate == 1.0
    assert all(acc >= 0.5 for acc in metrics.category_accuracy.values())
    assert metrics.model_calls is not None and metrics.model_calls_saved_vs_advanced is not None
    assert set(metrics.category_accuracy.keys()) == set(UPGRADED_V2_CATEGORIES)
    assert metrics.mean_latency_ms is not None and metrics.p95_latency_ms is not None
    assert set(metrics.evaluation_mode_breakdown.keys()) == {
        "deterministic_offline",
        "mocked_fault_injection",
        "live_or_mocked",
    }


def test_p11_v2_fairness_modes_and_quota_live_plans_make_zero_calls(tmp_path) -> None:
    provider_calls = 0

    def fail_if_called(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(500)

    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'p11_plans.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(fail_if_called))
    client = TestClient(app)

    meta = client.get("/api/v1/benchmarks/v2/dataset").json()
    assert meta["evaluation_mode_counts"] == {
        "deterministic_offline": 6,
        "mocked_fault_injection": 2,
        "live_or_mocked": 14,
    }
    assert meta["category_evaluation_modes"]["truncation_recovery_budget"] == "mocked_fault_injection"

    plans_res = client.get("/api/v1/benchmarks/v2/live-plans").json()
    assert plans_res["zero_live_calls_made"] is True
    assert plans_res["requires_explicit_owner_approval"] is True
    plans = {p["plan_id"]: p for p in plans_res["plans"]}
    assert plans["plan_a_minimal_smoke"]["excluded_fault_injection_cases"] == ["v2-trunc-001", "v2-trunc-002"]
    assert plans["plan_a_minimal_smoke"]["recommended"] is True
    assert plans["plan_a_minimal_smoke"]["hard_max_external_attempts"] == 10
    assert plans["plan_a_minimal_smoke"]["estimated_external_attempts"] <= 10
    assert plans["plan_b_matched_comparison"]["hard_max_external_attempts"] == 30
    assert plans["plan_b_matched_comparison"]["estimated_external_attempts"] <= 30
    assert plans["plan_c_extended_sweep"]["hard_max_external_attempts"] == 60
    assert plans["plan_c_extended_sweep"]["estimated_external_attempts"] <= 60
    from app.benchmark.v2_runner import load_latest_v2_evidence

    ev_missing = load_latest_v2_evidence(tmp_path / "missing_v2.json")
    assert ev_missing.status == "not_run_yet"
    assert ev_missing.live_evaluation_pending is True
    ev = client.get("/api/v1/benchmarks/v2/evidence").json()
    assert ev["status"] in {"not_run_yet", "available"}
    if ev["status"] == "not_run_yet":
        assert ev["live_evaluation_pending"] is True
    else:
        assert ev["evidence"]["plan_id"] == "plan_a_minimal_smoke"
    assert provider_calls == 0


def test_p11_v2_bounded_runner_deterministic_and_approval_gate(tmp_path) -> None:
    provider_calls = 0

    def fail_if_called(_req: httpx.Request) -> httpx.Response:
        nonlocal provider_calls
        provider_calls += 1
        return httpx.Response(500)

    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'p11_det.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(fail_if_called))
    client = TestClient(app)

    # Live run rejected cleanly without owner_approved=true
    blocked = client.post(
        "/api/v1/benchmarks/v2/run",
        json={
            "mode": "live_approved",
            "owner_approved": False,
            "plan_id": "plan_a_minimal_smoke",
            "hard_max_external_calls": 10,
        },
    )
    assert blocked.status_code == 400
    assert provider_calls == 0

    # Non-deterministic case rejected in deterministic_only mode
    bad_case = client.post(
        "/api/v1/benchmarks/v2/run",
        json={"mode": "deterministic_only", "case_ids": ["v2-fact-001"]},
    )
    assert bad_case.status_code == 400

    # Deterministic offline subset runs all 6 zero-call cases cleanly
    det_res = client.post(
        "/api/v1/benchmarks/v2/run",
        json={"mode": "deterministic_only", "plan_id": "deterministic_subset"},
    )
    assert det_res.status_code == 200
    body = det_res.json()
    assert body["status"] == "completed"
    assert body["used_external_calls"] == 0
    assert body["used_http_attempts"] == 0
    assert body["pipeline_metrics"]["adaptive"]["overall_pass_rate"] == 1.0
    assert [c["evaluation_mode"] for c in body["cohorts"]] == ["deterministic_offline"]
    assert provider_calls == 0


def test_p11_v2_bounded_runner_caps_calls_and_aborts_on_429(tmp_path) -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Lisbon"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 2, "totalTokenCount": 14},
            },
        )

    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'p11_cap.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(handler))
    client = TestClient(app)

    # Immediate abort on HTTP 429
    abort_res = client.post(
        "/api/v1/benchmarks/v2/run",
        json={
            "mode": "mocked_transport",
            "plan_id": "plan_a_minimal_smoke",
            "pipelines": ["adaptive"],
            "hard_max_external_calls": 10,
            "stop_on_429": True,
        },
    ).json()
    assert abort_res["status"] == "halted_429_rate_limited"
    assert abort_res["halted_reason"] == "rate_limited_429"
    assert call_count == 2
    assert abort_res["total_pairs_executed"] < abort_res["total_pairs_planned"]

    # Hard cap stops remaining calls once cap reached
    call_count = 0

    def ok_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Lisbon"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2, "totalTokenCount": 12},
            },
        )

    app_cap = create_app(settings=settings, transport=httpx.MockTransport(ok_handler))
    cap_res = TestClient(app_cap).post(
        "/api/v1/benchmarks/v2/run",
        json={
            "mode": "mocked_transport",
            "plan_id": "plan_b_matched_comparison",
            "pipelines": ["fixed_advanced", "adaptive"],
            "hard_max_external_calls": 3,
            "stop_on_429": True,
        },
    ).json()
    assert cap_res["status"] == "partial_budget_stopped"
    assert cap_res["halted_reason"] == "hard_max_external_calls_reached"
    assert cap_res["used_external_calls"] <= 3
    assert call_count <= 3


def test_p11_phase11_evidence_bundle_reads_persisted_files_and_handles_missing(tmp_path) -> None:
    from app.benchmark.v2_runner import load_phase11_evidence_bundle

    # Missing files return honest "unavailable" without fabricating numbers
    missing = load_phase11_evidence_bundle(
        submission_dir=tmp_path / "does_not_exist",
        v2_evidence_path=tmp_path / "no_v2.json",
    )
    assert missing.offline_arithmetic.status == "unavailable"
    assert missing.failure_recovery.status == "unavailable"
    assert missing.feedback_optimizer.status == "unavailable"
    assert missing.v2_live_evidence.status == "not_run_yet"
    assert missing.v2_live_evidence.live_evaluation_pending is True

    # Real persisted workspace artifacts load cleanly via API with 0 external calls
    settings = _offline_settings()
    settings.neuroroute_benchmark_database_url = f"sqlite:///{tmp_path / 'p11_ev.db'}"
    app = create_app(settings=settings, transport=httpx.MockTransport(lambda _r: httpx.Response(500)))
    ev = TestClient(app).get("/api/v1/benchmarks/phase11-evidence").json()
    assert ev["offline_arithmetic"]["status"] == "available"
    assert ev["offline_arithmetic"]["external_api_calls_made"] == 0
    assert ev["offline_arithmetic"]["upgraded_phase_11"]["deterministic_offload_rate"] == 1.0
    assert ev["failure_recovery"]["status"] == "available"
    assert ev["failure_recovery"]["upgraded_phase_11"]["recoverable_recovery_success_rate"] == 1.0
    assert len(ev["failure_recovery"]["scenario_deltas"]) == 12
    assert ev["feedback_optimizer"]["status"] == "available"
    assert ev["feedback_optimizer"]["production_db_check"]["production_db_unchanged"] is True
    assert isinstance(ev["v2_live_evidence"]["live_evaluation_pending"], bool)
    if ev["v2_live_evidence"]["status"] == "available":
        assert ev["v2_live_evidence"]["evidence"]["execution_mode"] == "live_approved"
    else:
        assert ev["v2_live_evidence"]["live_evaluation_pending"] is True
