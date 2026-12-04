"""Tests for health check endpoints and CORS configuration."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _isolated_settings(**overrides: object) -> Settings:
    overrides.setdefault("neuroroute_database_url", "sqlite:///:memory:")
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_root_and_api_health_unconfigured_slots() -> None:
    app = create_app(settings=_isolated_settings())
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    assert root.json() == {
        "service": "NeuroRoute AI",
        "version": "0.3.0",
        "phase": "Phase 5A: Benchmark Lab and Adaptive Inference",
        "health": "/api/v1/health",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }

    favicon = client.get("/favicon.ico")
    assert favicon.status_code == 204
    assert not favicon.content

    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "NeuroRoute AI"
        assert body["phase"] == "Phase 5A: Benchmark Lab and Adaptive Inference"
        assert body["configured_slots"] == 0
        assert body["total_slots"] == 4


def test_health_counts_configured_slots_and_allows_frontend_cors() -> None:
    app = create_app(
        settings=_isolated_settings(
            groq_api_key="test-groq-key",
            gemini_api_key="test-gemini-key",
        )
    )
    client = TestClient(app)

    resp = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    body = resp.json()
    assert body["configured_slots"] == 4
    assert body["total_slots"] == 4
