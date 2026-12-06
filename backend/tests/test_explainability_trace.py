"""Tests for Priority 5 structured routing decision summary and legacy Unknown fallback."""

from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.database import session_scope
from app.db.models import InferenceRun, WorkflowRunDetail
from app.main import create_app


def _settings() -> Settings:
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


def test_p5_decision_summary_on_deterministic_and_escalated_runs() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "cut off"}]}, "finishReason": "MAX_TOKENS"}],
                    "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 3, "thoughtsTokenCount": 400, "totalTokenCount": 423},
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Recovered cleanly after budget adaptation."}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 8, "totalTokenCount": 28},
            },
        )

    app = create_app(settings=_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)

    # 1. Deterministic offline arithmetic run
    calc = client.post("/api/v1/infer", json={"query": "Divide 144 by 12"}).json()
    summary = calc["routing_decision_summary"]
    assert summary is not None
    assert summary["is_legacy_partial"] is False
    assert summary["selected_components"] == ["tool.calculator"]
    assert "0 model calls" in summary["avoided_calls_reason"]
    assert "0 LLM tokens" in summary["budget_allocation"]
    assert "deterministic_arithmetic=passed" in summary["verification_outcome"]
    assert summary["escalation_trigger"] == "None"
    assert summary["strategy_changes"] == []

    # Persisted workflow endpoint exposes exact saved summary
    wf = client.get(f"/api/v1/infer/{calc['run_id']}/workflow").json()
    assert wf["decision_summary"]["selected_components"] == ["tool.calculator"]
    assert wf["decision_summary"]["is_legacy_partial"] is False

    # 2. Escalated run surfaces strategy changes and trigger honestly
    esc = client.post(
        "/api/v1/infer",
        json={"query": "Explain bounded escalation in distributed DAG systems.", "optimization_preference": "speed"},
    ).json()
    esc_summary = esc["routing_decision_summary"]
    assert esc["execution_status"] == "completed"
    assert esc_summary["escalation_trigger"] != "None"
    assert len(esc_summary["strategy_changes"]) == 1
    assert "truncated_response: succeeded" in esc_summary["strategy_changes"][0]


def test_p5_legacy_run_without_decision_event_returns_honest_unknown_fallback() -> None:
    app = create_app(settings=_settings())
    session_factory = app.state.session_factory
    with session_scope(session_factory) as session:
        run = InferenceRun(
            id="legacy123",
            endpoint="/api/v1/infer",
            request_summary="Historical legacy run",
            status="failed",
            complexity_tier="standard_reasoning",
            complexity_score=0.55,
            total_latency_ms=410.0,
        )
        session.add(run)
        session.flush()
        session.add(
            WorkflowRunDetail(
                run_id="legacy123",
                optimization_preference="balanced",
                workflow_json=json.dumps(
                    {
                        "graph_id": "g_old",
                        "revision": 0,
                        "nodes": [{"node_id": "synth_1", "component_id": "model.advanced", "status": "failed"}],
                        "edges": [],
                        "rationale": "Legacy baseline DAG.",
                    }
                ),
                revisions_json="[]",
                confidence_json="{}",
                budget_json="{}",
                termination_reason="Provider execution failed (truncated_response)",
            )
        )

    wf = TestClient(app).get("/api/v1/infer/legacy123/workflow").json()
    summary = wf["decision_summary"]
    assert summary["is_legacy_partial"] is True
    assert summary["complexity_band"] == "Unknown"
    assert summary["budget_allocation"] == "Unknown"
    assert summary["avoided_calls_reason"] == "Unknown"
    assert summary["selected_components"] == ["model.advanced"]
    assert summary["final_stopping_reason"] == "Provider execution failed (truncated_response)"
