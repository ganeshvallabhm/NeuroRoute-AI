"""OpenAI-compatible REST adapter (Groq, OpenRouter, OpenAI, LM Studio, Ollama /v1)."""

from typing import Any

from app.adapters.base import (
    AdapterError,
    BaseModelAdapter,
    ModelRequest,
    ModelResponse,
    TokenUsage,
    is_local_url,
)


class OpenAICompatibleAdapter(BaseModelAdapter):
    """Adapter targeting any OpenAI-compatible /chat/completions endpoint."""

    provider = "openai_compatible"

    def is_configured(self) -> bool:
        return self.missing_configuration_reason() is None

    def missing_configuration_reason(self) -> str | None:
        if not self.base_url:
            return "Missing base URL for OpenAI-compatible provider."
        if not self.model_id:
            return "Missing model_id for OpenAI-compatible provider."
        if not is_local_url(self.base_url) and not self.api_key:
            return f"Missing API key for remote endpoint ({self.base_url})."
        return None

    def _build_messages(self, request: ModelRequest) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = [
            {"role": msg.role, "content": msg.content} for msg in request.messages
        ]
        if request.image_base64 and request.image_mime_type:
            data_url = f"data:{request.image_mime_type};base64,{request.image_base64}"
            for item in reversed(serialized):
                if item["role"] == "user":
                    text_content = str(item["content"])
                    item["content"] = [
                        {"type": "text", "text": text_content},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ]
                    break
        return serialized

    async def generate(self, request: ModelRequest) -> ModelResponse:
        if not self.is_configured():
            raise AdapterError(
                self.missing_configuration_reason() or "Adapter is unconfigured.",
                kind="unconfigured",
            )

        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": self._build_messages(request),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        url = f"{self.base_url}/chat/completions"
        data, elapsed_ms = await self._post_json(
            url,
            payload=payload,
            headers=headers,
            timeout_seconds=request.timeout_seconds,
        )

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise AdapterError("OpenAI-compatible response contained no choices.", kind="error")

        first = choices[0]
        message = first.get("message") if isinstance(first, dict) else None
        raw_content = message.get("content") if isinstance(message, dict) else None

        if isinstance(raw_content, list):
            content = "".join(
                str(part.get("text", "")) for part in raw_content if isinstance(part, dict)
            ).strip()
        elif isinstance(raw_content, str):
            content = raw_content.strip()
        else:
            content = ""

        if not content:
            raise AdapterError("OpenAI-compatible response returned empty content.", kind="error")

        raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        details = raw_usage.get("completion_tokens_details")
        reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
        usage = TokenUsage(
            prompt_tokens=raw_usage.get("prompt_tokens"),
            completion_tokens=raw_usage.get("completion_tokens"),
            thinking_tokens=reasoning if isinstance(reasoning, int) else None,
            total_tokens=raw_usage.get("total_tokens"),
            raw_usage=raw_usage or None,
        )

        return ModelResponse(
            provider=self.provider,
            model_id=str(data.get("model") or self.model_id),
            content=content,
            latency_ms=elapsed_ms,
            usage=usage,
            finish_reason=first.get("finish_reason") if isinstance(first, dict) else None,
        )
