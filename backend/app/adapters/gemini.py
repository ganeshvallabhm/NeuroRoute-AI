"""Google Gemini REST API adapter."""

from typing import Any

from app.adapters.base import (
    AdapterError,
    BaseModelAdapter,
    ModelRequest,
    ModelResponse,
    TokenUsage,
)


class GeminiAdapter(BaseModelAdapter):
    """Adapter targeting Google Gemini generateContent REST API."""

    provider = "gemini"

    def is_configured(self) -> bool:
        return self.missing_configuration_reason() is None

    def missing_configuration_reason(self) -> str | None:
        if not self.base_url:
            return "Missing base URL for Gemini provider."
        if not self.model_id:
            return "Missing model_id for Gemini provider."
        if not self.api_key:
            return "Missing GEMINI_API_KEY for Gemini provider."
        return None

    def _build_payload(self, request: ModelRequest) -> dict[str, Any]:
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in request.messages:
            if msg.role == "system":
                system_texts.append(msg.content)
                continue
            gemini_role = "model" if msg.role == "assistant" else "user"
            contents.append({"role": gemini_role, "parts": [{"text": msg.content}]})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": "Proceed."}]})

        if request.image_base64 and request.image_mime_type:
            image_part = {
                "inlineData": {
                    "mimeType": request.image_mime_type,
                    "data": request.image_base64,
                }
            }
            for item in reversed(contents):
                if item["role"] == "user":
                    item["parts"].append(image_part)
                    break

        generation_config: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        normalized_model = self.model_id.strip().lower()
        if (
            request.reasoning_effort is not None
            and normalized_model.startswith("gemini-3")
            and "lite" not in normalized_model
        ):
            thinking_level = request.reasoning_effort
            if "pro" in normalized_model and thinking_level == "minimal":
                thinking_level = "low"
            generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_texts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }
        return payload

    async def generate(self, request: ModelRequest) -> ModelResponse:
        if not self.is_configured():
            raise AdapterError(
                self.missing_configuration_reason() or "Gemini adapter is unconfigured.",
                kind="unconfigured",
            )

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key or "",
        }
        url = f"{self.base_url}/models/{self.model_id}:generateContent"
        data, elapsed_ms = await self._post_json(
            url,
            payload=self._build_payload(request),
            headers=headers,
            timeout_seconds=request.timeout_seconds,
        )

        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise AdapterError("Gemini response contained no candidate outputs.", kind="error")

        first = candidates[0]
        content_obj = first.get("content") if isinstance(first, dict) else None
        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
        text_fragments = [
            str(part.get("text", ""))
            for part in (parts or [])
            if isinstance(part, dict) and part.get("text") and not part.get("thought")
        ]
        content = "".join(text_fragments).strip()
        if not content:
            raise AdapterError("Gemini candidate contained empty text output.", kind="error")

        raw_usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        thinking_tokens = raw_usage.get("thoughtsTokenCount")
        usage = TokenUsage(
            prompt_tokens=raw_usage.get("promptTokenCount"),
            completion_tokens=raw_usage.get("candidatesTokenCount"),
            thinking_tokens=thinking_tokens if isinstance(thinking_tokens, int) else None,
            total_tokens=raw_usage.get("totalTokenCount"),
            raw_usage=raw_usage or None,
        )

        return ModelResponse(
            provider=self.provider,
            model_id=self.model_id,
            content=content,
            latency_ms=elapsed_ms,
            usage=usage,
            finish_reason=first.get("finishReason") if isinstance(first, dict) else None,
        )
