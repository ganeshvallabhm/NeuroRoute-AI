"""Tests for provider-independent AI adapters and model connectivity endpoints."""

import json

from fastapi.testclient import TestClient
import httpx

from app.adapters.base import ModelMessage, ModelRequest
from app.adapters.gemini import GeminiAdapter
from app.adapters.ollama import OllamaAdapter
from app.adapters.openai_compatible import OpenAICompatibleAdapter
from app.core.config import Settings
from app.main import create_app


def _isolated_settings(**overrides: object) -> Settings:
    overrides.setdefault("neuroroute_database_url", "sqlite:///:memory:")
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


async def test_unconfigured_adapters_report_honestly_without_fabrication() -> None:
    openai_adapter = OpenAICompatibleAdapter(
        slot="lightweight",
        model_id="llama-3.1-8b-instant",
        base_url="https://api.groq.com/openai/v1",
        api_key=None,
    )
    gemini_adapter = GeminiAdapter(
        slot="vision",
        model_id="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key=None,
    )

    assert not openai_adapter.is_configured()
    assert not gemini_adapter.is_configured()

    res_openai = await openai_adapter.check_connectivity()
    res_gemini = await gemini_adapter.check_connectivity()

    assert res_openai.status == "unconfigured"
    assert res_openai.reachable is False
    assert res_openai.response_preview is None
    assert "Missing API key" in (res_openai.error or "")

    assert res_gemini.status == "unconfigured"
    assert res_gemini.reachable is False
    assert res_gemini.response_preview is None


async def test_openai_compatible_adapter_mock_transport() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "model": "llama-3.1-8b-instant",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 2,
                    "total_tokens": 13,
                },
            },
        )

    adapter = OpenAICompatibleAdapter(
        slot="lightweight",
        model_id="llama-3.1-8b-instant",
        base_url="https://api.groq.com/openai/v1",
        api_key="secret-groq-key",
        transport=httpx.MockTransport(handler),
    )

    result = await adapter.check_connectivity("Reply with OK.")
    assert result.status == "connected"
    assert result.reachable is True
    assert result.response_preview == "OK"
    assert result.usage is not None
    assert result.usage.total_tokens == 13
    assert result.latency_ms is not None and result.latency_ms >= 0.0
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["auth"] == "Bearer secret-groq-key"


async def test_gemini_adapter_mock_transport_and_multimodal_payload() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key_header"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "Internal reasoning"},
                                {"text": "Image verified OK."},
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 20,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 24,
                },
            },
        )

    adapter = GeminiAdapter(
        slot="vision",
        model_id="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="secret-gemini-key",
        transport=httpx.MockTransport(handler),
    )

    response = await adapter.generate(
        ModelRequest(
            messages=[
                ModelMessage(role="system", content="Be concise."),
                ModelMessage(role="user", content="Describe image."),
            ],
            image_base64="ZmFrZQ==",
            image_mime_type="image/png",
        )
    )
    assert response.content == "Image verified OK."
    assert response.usage.total_tokens == 24
    assert captured["key_header"] == "secret-gemini-key"
    assert "secret-gemini-key" not in str(captured["url"])
    body = captured["body"]
    assert isinstance(body, dict)
    assert "systemInstruction" in body
    assert body["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/png"


async def test_ollama_adapter_and_error_handling() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://localhost:11434/api/chat"
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:1b",
                "message": {"role": "assistant", "content": "OK"},
                "done_reason": "stop",
                "prompt_eval_count": 9,
                "eval_count": 1,
            },
        )

    adapter = OllamaAdapter(
        slot="lightweight",
        model_id="llama3.2:1b",
        base_url="http://localhost:11434",
        transport=httpx.MockTransport(ok_handler),
    )
    assert adapter.is_configured() is True
    res = await adapter.check_connectivity()
    assert res.status == "connected"
    assert res.usage is not None
    assert res.usage.estimated_cost_usd == 0.0
    assert res.usage.total_tokens == 10

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    failing_adapter = OllamaAdapter(
        slot="lightweight",
        model_id="llama3.2:1b",
        base_url="http://localhost:11434",
        transport=httpx.MockTransport(timeout_handler),
    )
    fail_res = await failing_adapter.check_connectivity()
    assert fail_res.status == "unreachable"
    assert fail_res.reachable is False


def test_models_status_and_connectivity_endpoints_never_leak_secrets() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
                },
            )
        return httpx.Response(401, text="Invalid key")

    secret_value = "super-secret-groq-value-123"
    settings = _isolated_settings(
        groq_api_key=secret_value,
        neuroroute_vision_provider="ollama",
        neuroroute_vision_model_id="llava:7b",
    )
    app = create_app(settings=settings, transport=httpx.MockTransport(handler))
    client = TestClient(app)

    status_resp = client.get("/api/v1/models/status")
    assert status_resp.status_code == 200
    assert secret_value not in status_resp.text
    status_data = status_resp.json()
    assert status_data["total_count"] == 4
    # lightweight + advanced (Groq) + vision (ollama default URL) configured; verifier unconfigured
    assert status_data["configured_count"] == 3

    probe_resp = client.post(
        "/api/v1/models/test-connectivity",
        json={"slot": "lightweight", "prompt": "Reply with OK."},
    )
    assert probe_resp.status_code == 200
    assert secret_value not in probe_resp.text
    probe_data = probe_resp.json()
    assert probe_data["connected_count"] == 1
    assert probe_data["results"][0]["status"] == "connected"
    assert probe_data["results"][0]["response_preview"] == "OK"


async def test_gemini_thinking_config_only_sent_for_supported_gemini3_reasoning_models() -> None:
    payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1, "totalTokenCount": 6},
            },
        )

    transport = httpx.MockTransport(handler)
    req = ModelRequest(
        messages=[ModelMessage(role="user", content="Ping")],
        max_tokens=64,
        reasoning_effort="minimal",
    )

    flash3 = GeminiAdapter(
        slot="advanced",
        model_id="gemini-3-flash-preview",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="test-key",
        transport=transport,
    )
    pro3 = GeminiAdapter(
        slot="advanced",
        model_id="gemini-3-pro-preview",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="test-key",
        transport=transport,
    )
    lite35 = GeminiAdapter(
        slot="lightweight",
        model_id="gemini-3.5-flash-lite",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="test-key",
        transport=transport,
    )
    flash25 = GeminiAdapter(
        slot="lightweight",
        model_id="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="test-key",
        transport=transport,
    )

    for adapter in (flash3, pro3, lite35, flash25):
        await adapter.generate(req)

    assert payloads[0]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    assert payloads[1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in payloads[2]["generationConfig"]
    assert "thinkingConfig" not in payloads[3]["generationConfig"]
