"""Provider-independent AI model adapters and slot registry."""

from app.adapters.base import (
    AdapterError,
    BaseModelAdapter,
    ConnectivityResult,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TokenUsage,
)
from app.adapters.gemini import GeminiAdapter
from app.adapters.ollama import OllamaAdapter
from app.adapters.openai_compatible import OpenAICompatibleAdapter
from app.adapters.registry import AdapterRegistry, SlotStatus

__all__ = [
    "AdapterError",
    "AdapterRegistry",
    "BaseModelAdapter",
    "ConnectivityResult",
    "GeminiAdapter",
    "ModelMessage",
    "ModelRequest",
    "ModelResponse",
    "OllamaAdapter",
    "OpenAICompatibleAdapter",
    "SlotStatus",
    "TokenUsage",
]
