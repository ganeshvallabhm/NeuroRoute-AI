"""Tests for telemetry thinking-token accounting, cost separation, vision bounds, and reliability."""

import io

from fastapi.testclient import TestClient
import httpx
from PIL import Image

from app.adapters.base import TokenUsage
from app.core.config import Settings
from app.main import create_app
from app.services.telemetry import ComponentTelemetryInput, TelemetryService


def _make_png_bytes(width: int = 4, height: int = 4, color: tuple[int, int, int] = (200, 10, 10)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_telemetry_thinking_tokens_missing_usage_and_cost_separation() -> None:
    app = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url="sqlite:///:memory:",
            neuroroute_billing_mode="free_tier",
            neuroroute_model_pricing_json="{}",
        )
    )
    telemetry: TelemetryService = app.state.telemetry_service

    # Case 1: Gemini response with thinking tokens where total > prompt + visible completion
    run1 = telemetry.record_run(
        endpoint="/smoke/thinking",
        request_summary="thinking test",
        status="success",
        total_latency_ms=1725.5,
        components=[
            ComponentTelemetryInput(
                component_id="model.advanced",
                component_category="model",
                provider="gemini",
                model_id="gemini-3-flash-preview",
                latency_ms=1725.5,
                is_model_call=True,
                status="success",
                usage=TokenUsage(
                    prompt_tokens=20,
                    completion_tokens=2,
                    thinking_tokens=120,
                    total_tokens=142,
                    raw_usage={
                        "promptTokenCount": 20,
                        "candidatesTokenCount": 2,
                        "thoughtsTokenCount": 120,
                        "totalTokenCount": 142,
                    },
                ),
            )
        ],
    )

    # Case 2: Missing provider usage metadata & unknown pricing
    run2 = telemetry.record_run(
        endpoint="/smoke/missing-usage",
        request_summary="missing usage test",
        status="success",
        total_latency_ms=500.0,
        components=[
            ComponentTelemetryInput(
                component_id="model.lightweight",
                component_category="model",
                provider="gemini",
                model_id="gemini-3.5-flash-lite",
                latency_ms=500.0,
                is_model_call=True,
                status="success",
                usage=None,
            )
        ],
    )

    client = TestClient(app)
    r1_detail = client.get(f"/api/v1/telemetry/runs/{run1}").json()
    assert r1_detail["total_prompt_tokens"] == 20
    assert r1_detail["total_completion_tokens"] == 2
    assert r1_detail["total_thinking_tokens"] == 120
    assert r1_detail["total_tokens"] == 142
    # Cost is free_tier actual=0.0, equivalent=None ("unknown" when pricing unconfigured)
    assert r1_detail["actual_billed_cost_usd"] == 0.0
    assert r1_detail["estimated_equivalent_cost_usd"] is None
    assert r1_detail["cost_status"] == "unknown"
    assert r1_detail["executions"][0]["raw_usage"]["thoughtsTokenCount"] == 120

    r2_detail = client.get(f"/api/v1/telemetry/runs/{run2}").json()
    assert r2_detail["total_tokens"] is None
    assert r2_detail["cost_status"] == "unknown"

    summary = client.get("/api/v1/telemetry/summary").json()
    assert summary["total_runs"] == 2
    assert summary["total_input_tokens"] == 20
    assert summary["total_output_tokens"] == 2
    assert summary["total_thinking_tokens"] == 120
    assert summary["total_provider_reported_tokens"] == 142
    assert summary["unknown_cost_execution_count"] == 2


def test_telemetry_configurable_pricing_estimation_without_double_counting() -> None:
    app = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url="sqlite:///:memory:",
            neuroroute_billing_mode="free_tier",
            neuroroute_model_pricing_json='{"gemini-3-flash-preview": {"input_per_1m": 0.50, "output_per_1m": 3.00}}',
        )
    )
    telemetry: TelemetryService = app.state.telemetry_service
    run_id = telemetry.record_run(
        endpoint="/smoke/pricing",
        request_summary="pricing test",
        status="success",
        total_latency_ms=100.0,
        components=[
            ComponentTelemetryInput(
                component_id="model.advanced",
                component_category="model",
                provider="gemini",
                model_id="gemini-3-flash-preview",
                latency_ms=100.0,
                is_model_call=True,
                status="success",
                usage=TokenUsage(
                    prompt_tokens=1_000_000,
                    completion_tokens=100_000,
                    thinking_tokens=400_000,
                    total_tokens=1_500_000,
                ),
            )
        ],
    )
    client = TestClient(app)
    detail = client.get(f"/api/v1/telemetry/runs/{run_id}").json()
    # Free tier actual billed remains 0.0; equivalent estimate = 1M*0.50 + 0.5M*3.00 = 2.0
    assert detail["actual_billed_cost_usd"] == 0.0
    assert detail["estimated_equivalent_cost_usd"] == 2.0
    assert detail["cost_status"] == "free_tier"


def test_vision_endpoint_validation_mocked_inference_and_secret_safety() -> None:
    secret_key = "test-secret-gemini-never-leak"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == secret_key
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": "Solid red test square."}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 300,
                    "candidatesTokenCount": 5,
                    "totalTokenCount": 305,
                },
            },
        )

    app = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url="sqlite:///:memory:",
            gemini_api_key=secret_key,
            neuroroute_max_image_bytes=2000,
            neuroroute_max_image_dimension=64,
        ),
        transport=httpx.MockTransport(handler),
    )
    client = TestClient(app)

    # Valid PNG
    valid_png = _make_png_bytes(8, 8)
    ok = client.post(
        "/api/v1/vision/analyze",
        data={"prompt": "Describe image."},
        files={"file": ("sample.png", valid_png, "image/png")},
    )
    assert ok.status_code == 200
    assert secret_key not in ok.text
    body = ok.json()
    assert body["vision"]["response"] == "Solid red test square."
    assert body["vision"]["width"] == 8
    assert body["vision"]["height"] == 8

    # Spoofed MIME / invalid bytes rejected
    spoofed = client.post(
        "/api/v1/vision/analyze",
        data={"prompt": "Describe image."},
        files={"file": ("bad.png", b"not-a-real-png", "image/png")},
    )
    assert spoofed.status_code == 400

    # Dimension overflow rejected (80x80 > 64px max)
    too_wide = _make_png_bytes(80, 80)
    dim_err = client.post(
        "/api/v1/vision/analyze",
        data={"prompt": "Describe image."},
        files={"file": ("wide.png", too_wide, "image/png")},
    )
    assert dim_err.status_code == 400

    # Byte size overflow rejected
    too_big = client.post(
        "/api/v1/vision/analyze",
        data={"prompt": "Describe image."},
        files={"file": ("huge.png", b"x" * 2500, "image/png")},
    )
    assert too_big.status_code == 413


async def test_reliability_no_retry_on_429_and_bounded_retry_on_503_and_timeout() -> None:
    calls_429 = 0

    def handler_429(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_429
        calls_429 += 1
        return httpx.Response(429, json={"error": {"message": "Quota exhausted"}})

    def _gemini_lw_settings(**extra: object) -> Settings:
        base: dict[str, object] = {
            "neuroroute_database_url": "sqlite:///:memory:",
            "neuroroute_lightweight_provider": "gemini",
            "neuroroute_lightweight_model_id": "gemini-3.5-flash-lite",
            "neuroroute_lightweight_base_url": "https://generativelanguage.googleapis.com/v1beta",
            "neuroroute_lightweight_api_key_env": "GEMINI_API_KEY",
            "neuroroute_retry_backoff_seconds": 0.0,
        }
        base.update(extra)
        return Settings(_env_file=None, **base)  # type: ignore[arg-type]

    app_429 = create_app(
        settings=_gemini_lw_settings(
            gemini_api_key="key-for-test",
            neuroroute_max_transient_retries=2,
        ),
        transport=httpx.MockTransport(handler_429),
    )
    res_429 = await app_429.state.component_registry.get("model.lightweight").execute(
        {"prompt": "Hello"}
    )
    assert res_429.status == "error"
    assert res_429.error_category == "rate_limited"
    assert calls_429 == 1  # Never retried quota-exhausted 429

    calls_503 = 0

    def handler_503(_request: httpx.Request) -> httpx.Response:
        nonlocal calls_503
        calls_503 += 1
        if calls_503 == 1:
            return httpx.Response(503, text="Temporary high demand")
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Recovered."}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 1, "totalTokenCount": 5},
            },
        )

    app_503 = create_app(
        settings=_gemini_lw_settings(
            gemini_api_key="key-for-test",
            neuroroute_max_transient_retries=1,
        ),
        transport=httpx.MockTransport(handler_503),
    )
    res_503 = await app_503.state.component_registry.get("model.lightweight").execute(
        {"prompt": "Hello"}
    )
    assert res_503.status == "success"
    assert res_503.output is not None
    assert res_503.output["content"] == "Recovered."
    assert calls_503 == 2

    # Timeout handling + prompt size cap + secret non-leakage
    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    secret_val = "secret-token-never-print"
    app_timeout = create_app(
        settings=_gemini_lw_settings(
            gemini_api_key=secret_val,
            neuroroute_max_transient_retries=1,
            neuroroute_max_prompt_chars=120,
        ),
        transport=httpx.MockTransport(handler_timeout),
    )
    res_timeout = await app_timeout.state.component_registry.get("model.lightweight").execute(
        {"prompt": "Hello"}
    )
    assert res_timeout.status == "timeout"
    assert res_timeout.error_category == "timeout"
    assert secret_val not in (res_timeout.error_message or "")

    # Oversized prompt rejected cleanly before hitting provider
    res_oversized = await app_timeout.state.component_registry.get("model.lightweight").execute(
        {"prompt": "x" * 150}
    )
    assert res_oversized.status == "error"
    assert res_oversized.error_category == "invalid_input"


async def test_file_sqlite_wal_verification_event_and_verifier_component(tmp_path: object) -> None:
    from pathlib import Path
    from sqlalchemy import text
    from app.db.database import session_scope
    from app.db.models import VerificationEscalationEvent

    db_file = Path(str(tmp_path)) / "test_wal.db"

    def verifier_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": "PASS: Calculation matches 8892."}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 42,
                    "candidatesTokenCount": 7,
                    "thoughtsTokenCount": 15,
                    "totalTokenCount": 64,
                },
            },
        )

    app = create_app(
        settings=Settings(
            _env_file=None,
            neuroroute_database_url=f"sqlite:///{db_file.as_posix()}",
            gemini_api_key="verifier-test-key",
        ),
        transport=httpx.MockTransport(verifier_handler),
    )

    with app.state.session_factory() as session:
        mode = session.execute(text("PRAGMA journal_mode")).scalar_one()
        assert str(mode).lower() == "wal"

    verifier_res = await app.state.component_registry.get("model.verifier").execute(
        {
            "query": "What is 247 * 36?",
            "candidate_answer": "8892",
            "evidence": "Calculator tool returned 8892.",
        }
    )
    assert verifier_res.status == "success"
    assert verifier_res.output is not None
    assert verifier_res.output["verified_flag"] is True
    assert verifier_res.usage is not None
    assert verifier_res.usage.thinking_tokens == 15

    run_id = app.state.telemetry_service.record_run(
        endpoint="/smoke/verifier",
        request_summary="verifier pass check",
        status="success",
        total_latency_ms=verifier_res.latency_ms,
        components=[
            ComponentTelemetryInput(
                component_id="model.verifier",
                component_category="verifier",
                provider=verifier_res.provider,
                model_id=verifier_res.model_id,
                latency_ms=verifier_res.latency_ms,
                usage=verifier_res.usage,
                is_model_call=True,
                status="success",
            )
        ],
    )
    with session_scope(app.state.session_factory) as session:
        session.add(
            VerificationEscalationEvent(
                run_id=run_id,
                event_type="verification",
                stage="post_tool_check",
                passed=True,
                confidence_score=0.95,
                from_component_id="tool.calculator",
                to_component_id="model.verifier",
                reason="Verified arithmetic match.",
            )
        )

    detail = TestClient(app).get(f"/api/v1/telemetry/runs/{run_id}").json()
    assert len(detail["verification_events"]) == 1
    assert detail["verification_events"][0]["passed"] is True
    assert detail["total_thinking_tokens"] == 15
    assert detail["total_tokens"] == 64
    app.state.db_engine.dispose()
