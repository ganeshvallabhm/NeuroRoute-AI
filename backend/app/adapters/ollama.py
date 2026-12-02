"""Native Ollama local inference REST adapter."""

from typing import Any

from app.adapters.base import (
    AdapterError,
    BaseModelAdapter,
    ModelRequest,
    ModelResponse,
    TokenUsage,
)


class OllamaAdapter(BaseModelAdapter):
    """Adapter targeting native Ollama /api/chat local inference endpoint."""

    provider = "ollama"

    def is_configured(self) -> bool:
        return self.missing_configuration_reason() is None

    def missing_configuration_reason(self) -> str | None:
        if not self.base_url:
            return "Missing OLLAMA_BASE_URL for Ollama provider."
        if not self.model_id:
            return "Missing model_id for Ollama provider."
        return None

    async def generate(self, request: ModelRequest) -> ModelResponse:
        if not self.is_configured():
            raise AdapterError(
                self.missing_configuration_reason() or "Ollama adapter is unconfigured.",
                kind="unconfigured",
            )

        messages: list[dict[str, Any]] = [
            {"role": msg.role, "content": msg.content} for msg in request.messages
        ]
        if request.image_base64:
            for item in reversed(messages):
                if item["role"] == "user":
                    item["images"] = [request.image_base64]
                    break

        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
            },
        }
        url = f"{self.base_url}/api/chat"
        data, elapsed_ms = await self._post_json(
            url,
            payload=payload,
            headers={"Content-Type": "application/json"},
            timeout_seconds=request.timeout_seconds,
        )

        message = data.get("message")
        content = str(message.get("content", "")).strip() if isinstance(message, dict) else ""
        if not content:
            raise AdapterError("Ollama response returned empty message content.", kind="error")

        prompt_tokens = data.get("prompt_eval_count")
        completion_tokens = data.get("eval_count")
        total_tokens: int | None = None
        if isinstance(prompt_tokens, int) or isinstance(completion_tokens, int):
            total_tokens = (prompt_tokens or 0) + (completion_tokens or 0)

        raw_usage = {
            k: data[k]
            for k in (
                "prompt_eval_count",
                "eval_count",
                "total_duration",
                "load_duration",
                "eval_duration",
            )
            if k in data
        }
        usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            raw_usage=raw_usage or None,
            actual_billed_cost_usd=0.0,
            estimated_equivalent_cost_usd=0.0,
            estimated_cost_usd=0.0,
            cost_status="free_tier",
        )

        return ModelResponse(
            provider=self.provider,
            model_id=str(data.get("model") or self.model_id),
            content=content,
            latency_ms=elapsed_ms,
            usage=usage,
            finish_reason=data.get("done_reason"),
        )
