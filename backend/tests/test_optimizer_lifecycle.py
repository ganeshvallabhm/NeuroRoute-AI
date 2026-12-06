"""Unit and integration tests for Priority 3 (Feedback-based routing optimizer & isolated lifecycle)."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.engine.optimizer import RoutingOptimizer, run_isolated_optimizer_evaluation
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
        neuroroute_verifier_provider="gemini",
        neuroroute_verifier_model_id="gemini-3-flash-preview",
        neuroroute_verifier_base_url="https://generativelanguage.googleapis.com/v1beta",
        neuroroute_verifier_api_key_env="GEMINI_API_KEY",
    )


def test_p3_isolated_six_step_lifecycle_and_zero_prod_db_mutation() -> None:
    report = run_isolated_optimizer_evaluation()
    assert report.is_simulated is True
    assert report.production_db_mutated is False
    assert report.model_api_calls_made == 0
    assert report.environment == "isolated_in_memory_sqlite"
    assert len(report.steps) == 6
    assert all(step.passed is True for step in report.steps)
    assert report.before_selected_component == "model.lightweight"
    assert report.after_selected_component == "model.advanced"
    assert report.after_correctness_rate > report.before_correctness_rate
    assert len(report.policy_audit_history) >= 1
    assert report.policy_audit_history[0].previous_component == "model.lightweight"
    assert report.policy_audit_history[0].selected_component == "model.advanced"

    # Also verify HTTP endpoint preserves empty live policy store and makes 0 provider calls
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    app = create_app(settings=_settings(), transport=httpx.MockTransport(handler))
    client = TestClient(app)
    sim_resp = client.post("/api/v1/routing/simulate-evaluation")
    assert sim_resp.status_code == 200
    sim_body = sim_resp.json()
    assert sim_body["is_simulated"] is True
    assert sim_body["production_db_mutated"] is False
    assert sim_body["model_api_calls_made"] == 0
    assert calls == 0

    # Production / live DB policy store must remain clean (0 simulated rows leaked)
    policy_resp = client.get("/api/v1/routing/policy").json()
    assert policy_resp["stats"] == []
    assert policy_resp["switch_margin_threshold"] == 0.08
    assert policy_resp["correctness_floor"] == 0.55


def test_p3_stability_against_single_label_and_contradictory_feedback() -> None:
    app = create_app(
        settings=_settings(),
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2, "totalTokenCount": 12},
                },
            )
        ),
    )
    client = TestClient(app)
    optimizer: RoutingOptimizer = app.state.routing_optimizer

    # Generate 6 runs on lightweight (50% correct = 3 true, 3 false) and 6 on advanced (50% correct)
    for idx in range(6):
        r1 = client.post("/api/v1/infer", json={"query": "Name one cloud storage service."}).json()
        client.post("/api/v1/feedback", json={"run_id": r1["run_id"], "is_correct": idx % 2 == 0})

        r2 = client.post(
            "/api/v1/infer",
            json={"query": "Name one cloud storage service.", "optimization_preference": "reliability"},
        ).json()
        client.post("/api/v1/feedback", json={"run_id": r2["run_id"], "is_correct": idx % 2 == 0})

    # Contradictory 50/50 split MUST retain default_component rather than thrashing
    chosen, reason = optimizer.select_preferred_model_component(
        capability_key="trivial_lookup",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    assert chosen == "model.lightweight"
    assert "confirmed" in reason.lower() or "retained" in reason.lower()

    # Unseen category falls back conservatively with explicit unseen-category explanation
    unseen_choice, unseen_reason = optimizer.select_preferred_model_component(
        capability_key="never_seen_before_band",
        default_component="model.lightweight",
        eligible_components=["model.lightweight", "model.advanced"],
        preference="balanced",
    )
    assert unseen_choice == "model.lightweight"
    assert "unseen category" in unseen_reason.lower()
