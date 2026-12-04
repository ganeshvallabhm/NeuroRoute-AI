"""Mocked integration tests for benchmark pipelines, lifecycle, persistence, limits, and APIs."""

import csv
import io
import json
import time

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import inspect, select

from app.core.config import Settings
from app.benchmark.evaluator import load_dataset
from app.benchmark.schemas import BenchmarkConfiguration
from app.benchmark.service import BenchmarkRunner
from app.db.models import (
    BenchmarkSessionRecord,
    DocumentRecord,
    InferenceFeedback,
    RoutingFeedbackStat,
    WorkflowRunDetail,
)
from app.main import create_app
from app.db.database import session_scope


def _mock_answer(text: str) -> str:
    lowered = text.lower()
    if "verify whether the candidate answer" in lowered:
        return "PASS: The response matches the supplied evidence."
    if "247 * 36" in lowered or "247*36" in lowered:
        return "8892"
    if "capital of portugal" in lowered:
        return "Lisbon"
    if "service kits per team" in lowered:
        return "24 kits"
    if "inspection interval" in lowered:
        return "90 days"
    if "requires_model" in lowered:
        return '{"route":"calculator","requires_model":false}'
    if "retries" in lowered:
        return '{"status":"ready","retries":0}'
    if "identify the main shape" in lowered:
        return "The image shows a red triangle."
    return "I cannot determine an answer from the supplied information."


def _build_app(tmp_path, handler) -> tuple[object, list[httpx.Request]]:
    seen_requests: list[httpx.Request] = []

    def recording_handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        return handler(request)

    settings = Settings(
        _env_file=None,
        neuroroute_database_url=f"sqlite:///{tmp_path / 'application.db'}",
        neuroroute_benchmark_database_url=f"sqlite:///{tmp_path / 'benchmarks.db'}",
        neuroroute_lightweight_provider="openai_compatible",
        neuroroute_lightweight_model_id="test-light",
        neuroroute_lightweight_base_url="https://provider.test/v1",
        neuroroute_lightweight_api_key_env="GROQ_API_KEY",
        neuroroute_advanced_provider="openai_compatible",
        neuroroute_advanced_model_id="test-advanced",
        neuroroute_advanced_base_url="https://provider.test/v1",
        neuroroute_advanced_api_key_env="GROQ_API_KEY",
        neuroroute_verifier_provider="openai_compatible",
        neuroroute_verifier_model_id="test-verifier",
        neuroroute_verifier_base_url="https://provider.test/v1",
        neuroroute_verifier_api_key_env="GROQ_API_KEY",
        neuroroute_vision_provider="gemini",
        neuroroute_vision_model_id="test-vision",
        groq_api_key="test-key",
        gemini_api_key="test-key",
        neuroroute_retry_backoff_seconds=0,
        neuroroute_max_transient_retries=1,
    )
    app = create_app(settings=settings, transport=httpx.MockTransport(recording_handler))
    return app, seen_requests


def _respond(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content)
    if "chat/completions" in request.url.path:
        messages = payload.get("messages", [])
        text = "\n".join(str(message.get("content", "")) for message in messages)
        content = _mock_answer(text)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
            },
        )
    parts = payload.get("contents", [{}])[0].get("parts", [])
    text = "\n".join(str(part.get("text", "")) for part in parts)
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {"parts": [{"text": _mock_answer(text)}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 12,
                "candidatesTokenCount": 5,
                "totalTokenCount": 17,
            },
        },
    )


def _wait_for_status(client: TestClient, session_id: str, statuses: set[str]) -> dict[str, object]:
    deadline = time.monotonic() + 10
    latest: dict[str, object] = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/benchmarks/sessions/{session_id}")
        assert response.status_code == 200
        latest = response.json()
        if latest["status"] in statuses:
            return latest
        time.sleep(0.01)
    raise AssertionError(f"Benchmark did not reach {statuses}; last state was {latest}")


def test_datasets_dry_run_and_version_validation_make_no_provider_requests(tmp_path) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        datasets = client.get("/api/v1/benchmarks/datasets")
        assert datasets.status_code == 200
        assert {item["case_count"] for item in datasets.json()} == {6, 20}

        dry_run = client.post(
            "/api/v1/benchmarks/dry-run",
            json={"suite": "smoke", "max_model_calls": 23},
        )
        assert dry_run.status_code == 200
        plan = dry_run.json()
        assert plan["estimated_model_calls"] == 16
        assert plan["maximum_permitted_model_calls"] == 23
        assert plan["execution_pairs"] == 18
        assert plan["no_provider_requests_made"] is True
        assert plan["pipelines"][0]["unsupported_cases"] == ["smoke-vision"]

        speed_plan = client.post(
            "/api/v1/benchmarks/dry-run",
            json={"suite": "smoke", "optimization_preference": "speed"},
        ).json()
        rel_plan = client.post(
            "/api/v1/benchmarks/dry-run",
            json={"suite": "smoke", "optimization_preference": "reliability"},
        ).json()
        assert speed_plan["estimated_model_calls"] == 15
        assert rel_plan["estimated_model_calls"] == 19

        invalid_version = client.post(
            "/api/v1/benchmarks/dry-run",
            json={"suite": "smoke", "dataset_version": "9.9.9"},
        )
        assert invalid_version.status_code == 422
        assert requests == []


def test_dry_run_does_not_estimate_calls_for_unconfigured_fixed_slots(tmp_path, monkeypatch) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app):
        lightweight = app.state.adapter_registry.get_adapter("lightweight")
        monkeypatch.setattr(lightweight, "is_configured", lambda: False)
        plan = app.state.benchmark_runner.dry_run(BenchmarkConfiguration(suite="smoke"))
        estimate = next(
            item for item in plan.pipelines if item.pipeline == "fixed_lightweight"
        )
        assert estimate.estimated_model_calls == 0
        assert estimate.model_configured is False
        assert plan.no_provider_requests_made is True
        assert requests == []


def test_all_pipelines_use_mocked_inputs_and_persist_actual_adaptive_results(tmp_path) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        started = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "max_model_calls": 100, "pacing_seconds": 0},
        )
        assert started.status_code == 202
        session_id = started.json()["session_id"]
        session = _wait_for_status(client, session_id, {"completed", "failed"})
        assert session["status"] == "completed", session
        assert session["configuration"]["optimization_preference"] == "balanced"
        assert session["current_case_id"] is None
        assert session["elapsed_execution_ms"] >= 0
        assert session["model_configuration"]["lightweight"]["model_id"] == "test-light"
        assert session["aggregates"]["fixed_lightweight"]["case_count"] == 6
        assert session["aggregates"]["adaptive"]["latency_observations"] == 6

        results_response = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results")
        assert results_response.status_code == 200
        results = results_response.json()
        assert len(results) == 18
        assert {(item["case_id"], item["pipeline"]) for item in results} == {
            (case, pipeline)
            for case in (
                "smoke-arithmetic",
                "smoke-factual",
                "smoke-document",
                "smoke-compound",
                "smoke-json",
                "smoke-vision",
            )
            for pipeline in ("fixed_lightweight", "fixed_advanced", "adaptive")
        }
        by_key = {(item["case_id"], item["pipeline"]): item for item in results}
        assert by_key[("smoke-vision", "fixed_lightweight")]["status"] == "unsupported"
        assert by_key[("smoke-vision", "fixed_advanced")]["status"] == "unsupported"
        assert by_key[("smoke-vision", "fixed_lightweight")]["latency_ms"] is not None
        assert by_key[("smoke-vision", "adaptive")]["status"] == "completed"
        assert by_key[("smoke-arithmetic", "adaptive")]["logical_model_calls"] == 0
        assert by_key[("smoke-arithmetic", "adaptive")]["total_tokens"] == 0
        assert by_key[("smoke-arithmetic", "adaptive")]["cost_status"] == "not_applicable"
        assert session["aggregates"]["adaptive"]["total_tokens"] is not None
        assert session["aggregates"]["adaptive"]["zero_call_token_cases"] == 1
        assert session["aggregates"]["adaptive"]["unknown_token_cases"] == 0
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["latency_ms"] is not None
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["input_tokens"] == 12
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["output_tokens"] == 5
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["total_tokens"] == 17
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["provider_total_tokens"] == 17
        assert by_key[("smoke-arithmetic", "fixed_lightweight")]["escalations"] == 0
        assert by_key[("smoke-document", "fixed_lightweight")]["grade"]["passed"] is True
        compound_adaptive = by_key[("smoke-compound", "adaptive")]
        assert compound_adaptive["grade"]["passed"] is True, json.dumps(compound_adaptive, indent=2)

        fixed_source_prompts = [
            json.loads(request.content)["messages"]
            for request in requests
            if "chat/completions" in request.url.path
            and "inspection interval is 90 days" in request.content.decode("utf-8").lower()
        ]
        assert fixed_source_prompts
        atlas_source_prompts = [
            request
            for request in requests
            if "service team receives 8 service kits" in request.content.decode("utf-8").lower()
        ]
        assert len(atlas_source_prompts) >= 3

        with app.state.benchmark_session_factory() as session_db:
            indexed_documents = list(session_db.execute(select(DocumentRecord)).scalars())
            workflows = list(session_db.execute(select(WorkflowRunDetail)).scalars())
            feedback_rows = list(session_db.execute(select(InferenceFeedback)).scalars())
            routing_rows = list(session_db.execute(select(RoutingFeedbackStat)).scalars())
        assert len(indexed_documents) == 1
        assert any("tool.tfidf_retriever" in item.workflow_json for item in workflows)
        assert feedback_rows == []
        assert routing_rows == []
        assert app.state.ingestion_service.list_documents() == []
        assert "benchmark_sessions" not in inspect(app.state.db_engine).get_table_names()
        assert "benchmark_sessions" in inspect(app.state.benchmark_engine).get_table_names()

        export_json = client.get(f"/api/v1/benchmarks/sessions/{session_id}/export.json")
        export_csv = client.get(f"/api/v1/benchmarks/sessions/{session_id}/export.csv")
        assert export_json.status_code == 200
        assert len(export_json.json()["results"]) == 18
        assert "dataset_version,suite,case_id,pipeline,category,status,passed" in export_csv.text
        assert "test-key" not in export_json.text
        assert "test-key" not in export_csv.text
        csv_rows = list(csv.DictReader(io.StringIO(export_csv.text)))
        assert len(csv_rows) == 18
        json_by_pair = {
            (row["case_id"], row["pipeline"]): row for row in export_json.json()["results"]
        }
        for csv_row in csv_rows:
            assert csv_row["session_id"] == session_id
            assert csv_row["dataset_id"] == "neuroroute-smoke"
            assert csv_row["dataset_version"] == "1.0.0"
            assert csv_row["suite"] == "smoke"
            matched_json = json_by_pair[(csv_row["case_id"], csv_row["pipeline"])]
            assert csv_row["status"] == matched_json["status"]
            assert csv_row["passed"] == str(matched_json["grade"]["passed"])


def test_budget_pause_resume_skips_completed_pairs_and_prevents_duplicates(tmp_path) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "max_model_calls": 1},
        )
        session_id = created.json()["session_id"]
        stopped = _wait_for_status(client, session_id, {"resource_limit", "failed"})
        assert stopped["status"] == "resource_limit"
        before = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        assert len(before) == 1
        first_result_id = before[0]["result_id"]
        assert before[0]["logical_model_calls"] == 1

        resumed = client.post(
            f"/api/v1/benchmarks/sessions/{session_id}/resume",
            json={"max_model_calls": 2},
        )
        assert resumed.status_code == 200
        stopped_again = _wait_for_status(client, session_id, {"resource_limit", "failed"})
        assert stopped_again["status"] == "resource_limit"
        after = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        assert len(after) == 2
        assert after[0]["result_id"] == first_result_id
        assert len({(item["case_id"], item["pipeline"]) for item in after}) == 2
        assert len(requests) == 2


def test_http_429_is_not_retried_or_resumed(tmp_path) -> None:
    calls = 0

    def quota_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, json={"error": {"message": "Quota exhausted"}})

    app, _ = _build_app(tmp_path, quota_handler)
    with TestClient(app) as client:
        started = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "max_provider_attempts": 4},
        )
        session_id = started.json()["session_id"]
        final = _wait_for_status(client, session_id, {"quota_exhausted", "failed"})
        assert final["status"] == "quota_exhausted"
        result = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()[0]
        assert result["error_category"] == "rate_limited"
        assert result["http_attempts"] == 1
        assert calls == 1
        resume = client.post(f"/api/v1/benchmarks/sessions/{session_id}/resume")
        assert resume.status_code == 409
        assert calls == 1


def test_cancel_is_safe_persists_partial_results_and_allows_resume(tmp_path) -> None:
    app, _ = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        started = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "pacing_seconds": 0.25, "max_model_calls": 100},
        )
        session_id = started.json()["session_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            progress = client.get(f"/api/v1/benchmarks/sessions/{session_id}").json()
            if progress["progress_completed"] >= 1:
                break
            time.sleep(0.01)
        assert progress["progress_completed"] >= 1

        cancel = client.post(f"/api/v1/benchmarks/sessions/{session_id}/cancel")
        assert cancel.status_code == 200
        cancelled = _wait_for_status(client, session_id, {"cancelled", "failed"})
        assert cancelled["status"] == "cancelled"
        prior = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        assert len(prior) == 1
        first_id = prior[0]["result_id"]

        resumed = client.post(
            f"/api/v1/benchmarks/sessions/{session_id}/resume",
            json={"max_execution_seconds": 120},
        )
        assert resumed.status_code == 200
        final = _wait_for_status(client, session_id, {"completed", "failed"})
        assert final["status"] == "completed", final
        results = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        assert len(results) == 18
        assert results[0]["result_id"] == first_id


def test_duplicate_active_sessions_and_model_call_attempt_cap(tmp_path) -> None:
    app, _ = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "pacing_seconds": 0.25, "max_model_calls": 1},
        )
        assert first.status_code == 202
        second = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke"},
        )
        assert second.status_code == 409
        session_id = first.json()["session_id"]
        final = _wait_for_status(client, session_id, {"resource_limit", "failed"})
        assert final["status"] == "resource_limit"


def test_provider_attempt_limit_is_enforced_for_transient_failures(tmp_path) -> None:
    attempts = 0

    def transient_then_success(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, text="temporary")
        return _respond(request)

    app, _ = _build_app(tmp_path, transient_then_success)
    with TestClient(app) as client:
        start = client.post(
            "/api/v1/benchmarks/sessions",
            json={
                "suite": "smoke",
                "max_model_calls": 1,
                "max_provider_attempts": 1,
            },
        )
        session_id = start.json()["session_id"]
        final = _wait_for_status(client, session_id, {"resource_limit", "failed"})
        assert final["status"] == "resource_limit"
        result = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()[0]
        assert result["status"] == "failed"
        assert result["http_attempts"] == 1
        assert attempts == 1


def test_process_restart_recovers_inflight_pair_without_reissuing_provider_call(tmp_path) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        configuration = BenchmarkConfiguration(
            suite="smoke",
            max_model_calls=2,
        )
        dataset = load_dataset("smoke")
        session_id = "interrupted-session"
        with session_scope(app.state.benchmark_session_factory) as db_session:
            db_session.add(
                BenchmarkSessionRecord(
                    id=session_id,
                    dataset_id=dataset.dataset_id,
                    dataset_version=dataset.version,
                    suite="smoke",
                    status="running",
                    configuration_json=configuration.model_dump_json(),
                    model_configuration_json="{}",
                    progress_completed=0,
                    progress_total=18,
                    estimated_model_calls=16,
                    maximum_model_calls=2,
                    current_case_id="smoke-arithmetic",
                    current_pipeline="fixed_lightweight",
                    reserved_model_calls=2,
                )
            )
        previous_runner = app.state.benchmark_runner
        recovered_runner = BenchmarkRunner(
            session_factory=app.state.benchmark_session_factory,
            orchestrator=app.state.benchmark_orchestrator,
            adapter_registry=app.state.adapter_registry,
            ingestion=app.state.benchmark_ingestion_service,
            settings=app.state.settings,
            call_guard=previous_runner._call_guard,
        )
        app.state.benchmark_runner = recovered_runner
        session = recovered_runner.get_session(session_id)
        assert session.status == "failed"
        interrupted = recovered_runner.get_results(session_id)
        assert len(interrupted) == 1
        assert interrupted[0].logical_model_calls is None
        assert interrupted[0].budget_model_calls_reserved == 2
        assert interrupted[0].error_category == "interrupted"

        response = client.post(
            f"/api/v1/benchmarks/sessions/{session_id}/resume",
            json={"max_model_calls": 1},
        )
        assert response.status_code == 409
        assert requests == []


def test_resume_records_active_pair_if_result_persistence_failed(tmp_path, monkeypatch) -> None:
    app, requests = _build_app(tmp_path, _respond)
    with TestClient(app) as client:
        runner = app.state.benchmark_runner
        persist_result = runner._persist_result
        fail_once = True

        def fail_first_persist(session_id: str, values: dict[str, object]) -> None:
            nonlocal fail_once
            if fail_once:
                fail_once = False
                raise RuntimeError("temporary benchmark database write failure")
            persist_result(session_id, values)

        monkeypatch.setattr(runner, "_persist_result", fail_first_persist)
        started = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "max_model_calls": 1},
        )
        session_id = started.json()["session_id"]
        failed = _wait_for_status(client, session_id, {"failed"})
        assert failed["status"] == "failed"
        assert len(requests) == 1

        resumed = client.post(
            f"/api/v1/benchmarks/sessions/{session_id}/resume",
            json={"max_model_calls": 1},
        )
        assert resumed.status_code == 200
        final = _wait_for_status(client, session_id, {"resource_limit", "failed"})
        assert final["status"] == "resource_limit"
        results = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        assert len(results) == 1
        assert results[0]["error_category"] == "interrupted"
        assert results[0]["budget_model_calls_reserved"] == 1
        assert len(requests) == 1


def test_adaptive_outage_attribution_and_unknown_failed_cost_coverage(tmp_path) -> None:
    def connect_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("DNS lookup failed", request=request)

    app, _ = _build_app(tmp_path, connect_error_handler)
    with TestClient(app) as client:
        started = client.post(
            "/api/v1/benchmarks/sessions",
            json={"suite": "smoke", "max_model_calls": 23, "pacing_seconds": 0},
        )
        assert started.status_code == 202
        session_id = started.json()["session_id"]
        final = _wait_for_status(client, session_id, {"completed", "failed"})
        assert final["status"] == "completed"

        results = client.get(f"/api/v1/benchmarks/sessions/{session_id}/results").json()
        by_key = {(item["case_id"], item["pipeline"]): item for item in results}

        arith = by_key[("smoke-arithmetic", "adaptive")]
        assert arith["status"] == "completed"
        assert arith["answer"] == "8892"
        assert arith["logical_model_calls"] == 0
        assert arith["cost_status"] == "not_applicable"

        factual = by_key[("smoke-factual", "adaptive")]
        assert factual["status"] == "failed"
        assert factual["escalations"] == 0
        assert factual["error_category"] == "unreachable"
        assert "ConnectError" in (factual["error_message"] or "")
        assert factual["model_provider"] == "openai_compatible"
        assert factual["model_id"] == "test-light"
        assert factual["cost_status"] == "unknown"
        assert factual["actual_billed_cost_usd"] is None

        adaptive_agg = final["aggregates"]["adaptive"]
        assert adaptive_agg["cost_coverage"] == 0.0
        assert adaptive_agg["priced_model_calls"] == 0
        assert adaptive_agg["unknown_cost_model_calls"] == adaptive_agg["model_calls"]
