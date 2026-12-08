"""Environment-driven application configuration without hardcoded secrets."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderKind = Literal["openai_compatible", "gemini", "ollama"]
ModelSlotName = Literal["lightweight", "advanced", "vision", "verifier"]

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _resolve_env_files() -> tuple[str, ...]:
    """Return existing .env paths from repo root and backend directory."""
    candidates = (_PROJECT_ROOT / ".env", _BACKEND_ROOT / ".env")
    return tuple(str(path) for path in candidates if path.exists())


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional .env files."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application & Server
    neuroroute_env: str = "development"
    neuroroute_app_name: str = "NeuroRoute AI"
    neuroroute_version: str = "0.3.0"
    neuroroute_phase: str = "Phase 5A: Benchmark Lab and Adaptive Inference"
    neuroroute_api_prefix: str = "/api/v1"
    neuroroute_backend_host: str = "127.0.0.1"
    neuroroute_backend_port: int = 8000
    neuroroute_cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5240",
            "http://127.0.0.1:5240",
        ]
    )
    neuroroute_database_url: str = "sqlite:///./neuroroute.db"
    neuroroute_benchmark_database_url: str = "sqlite:///./neuroroute_benchmarks.db"

    # Execution Guardrails, Reliability & Cost Accounting
    neuroroute_request_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    neuroroute_max_escalations: int = Field(default=2, ge=0, le=5)
    neuroroute_max_graph_nodes: int = Field(default=12, ge=1, le=50)
    neuroroute_max_transient_retries: int = Field(default=1, ge=0, le=3)
    neuroroute_retry_backoff_seconds: float = Field(default=0.75, ge=0.0, le=10.0)
    neuroroute_max_concurrent_model_calls: int = Field(default=4, ge=1, le=32)
    neuroroute_max_prompt_chars: int = Field(default=8000, ge=100, le=100000)
    neuroroute_max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    neuroroute_max_pdf_pages: int = Field(default=50, ge=1, le=500)
    neuroroute_max_image_bytes: int = Field(default=4 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    neuroroute_max_image_dimension: int = Field(default=4096, ge=64, le=16384)
    neuroroute_max_image_pixels: int = Field(default=16_000_000, ge=1024, le=100_000_000)
    neuroroute_billing_mode: Literal["free_tier", "paid", "unknown"] = "free_tier"
    neuroroute_model_pricing_json: str = "{}"

    # Provider Credentials (Optional; loaded safely as SecretStr)
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434"

    # Model Slot: Lightweight
    neuroroute_lightweight_provider: ProviderKind = "openai_compatible"
    neuroroute_lightweight_model_id: str = "llama-3.1-8b-instant"
    neuroroute_lightweight_base_url: str = "https://api.groq.com/openai/v1"
    neuroroute_lightweight_api_key_env: str = "GROQ_API_KEY"
    neuroroute_lightweight_api_key: SecretStr | None = None

    # Model Slot: Advanced
    neuroroute_advanced_provider: ProviderKind = "openai_compatible"
    neuroroute_advanced_model_id: str = "llama-3.3-70b-versatile"
    neuroroute_advanced_base_url: str = "https://api.groq.com/openai/v1"
    neuroroute_advanced_api_key_env: str = "GROQ_API_KEY"
    neuroroute_advanced_api_key: SecretStr | None = None

    # Model Slot: Vision
    neuroroute_vision_provider: ProviderKind = "gemini"
    neuroroute_vision_model_id: str = "gemini-3.5-flash-lite"
    neuroroute_vision_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    neuroroute_vision_api_key_env: str = "GEMINI_API_KEY"
    neuroroute_vision_api_key: SecretStr | None = None

    # Model Slot: Verifier
    neuroroute_verifier_provider: ProviderKind = "gemini"
    neuroroute_verifier_model_id: str = "gemini-3-flash-preview"
    neuroroute_verifier_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    neuroroute_verifier_api_key_env: str = "GEMINI_API_KEY"
    neuroroute_verifier_api_key: SecretStr | None = None

    def resolve_provider_key(self, env_name: str, direct_secret: SecretStr | None = None) -> str | None:
        """Resolve an API key from direct slot override or allowlisted provider fields."""
        if direct_secret is not None:
            raw_direct = direct_secret.get_secret_value().strip()
            if raw_direct:
                return raw_direct

        allowlisted_keys: dict[str, SecretStr | None] = {
            "GROQ_API_KEY": self.groq_api_key,
            "GEMINI_API_KEY": self.gemini_api_key,
            "OPENROUTER_API_KEY": self.openrouter_api_key,
            "OPENAI_API_KEY": self.openai_api_key,
        }
        secret = allowlisted_keys.get(env_name.strip().upper())
        if secret is None:
            return None
        value = secret.get_secret_value().strip()
        return value or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
