"""Bounded PNG/JPEG validation and vision model execution handler."""

import base64
from dataclasses import dataclass
import io
from typing import Any, Literal

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from app.adapters.base import AdapterError, ModelMessage, ModelRequest, TokenUsage
from app.adapters.registry import AdapterRegistry
from app.components.base import BaseComponent, ComponentError
from app.core.config import Settings
from app.services.reliability import ModelCallGuard

ALLOWED_IMAGE_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg"}
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/jpg"}


class VisionValidationError(ValueError):
    """Raised when an image upload fails format, size, or dimension checks."""

    def __init__(self, message: str, *, error_category: str = "invalid_input") -> None:
        super().__init__(message)
        self.error_category = error_category


@dataclass(frozen=True)
class ValidatedImage:
    """Validated image payload ready for vision model encoding."""

    mime_type: str
    image_format: str
    width: int
    height: int
    size_bytes: int
    base64_data: str


def validate_image_bytes(
    raw_bytes: bytes,
    *,
    claimed_content_type: str | None,
    settings: Settings,
) -> ValidatedImage:
    """Validate image byte bounds, real PNG/JPEG encoding, and pixel dimensions."""
    size_bytes = len(raw_bytes)
    if size_bytes == 0:
        raise VisionValidationError("Uploaded image file is empty.")
    if size_bytes > settings.neuroroute_max_image_bytes:
        raise VisionValidationError(
            f"Image size ({size_bytes} bytes) exceeds maximum allowed "
            f"({settings.neuroroute_max_image_bytes} bytes)."
        )

    normalized_mime = (claimed_content_type or "").split(";")[0].strip().lower()
    if normalized_mime and normalized_mime not in ALLOWED_IMAGE_MIMES:
        raise VisionValidationError(
            f"Unsupported image MIME type '{normalized_mime}'. Only PNG and JPEG are allowed.",
            error_category="unsupported_modality",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as verify_img:
            detected_format = (verify_img.format or "").upper()
            verify_img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise VisionValidationError(f"Invalid or corrupted image file: {exc}") from exc

    if detected_format not in ALLOWED_IMAGE_FORMATS:
        raise VisionValidationError(
            f"Unsupported image format '{detected_format or 'unknown'}'. Only PNG and JPEG are allowed.",
            error_category="unsupported_modality",
        )

    canonical_mime = ALLOWED_IMAGE_FORMATS[detected_format]
    if normalized_mime:
        expected_format = "PNG" if normalized_mime == "image/png" else "JPEG"
        if detected_format != expected_format:
            raise VisionValidationError(
                f"Image MIME type '{normalized_mime}' does not match decoded {detected_format} bytes."
            )

    with Image.open(io.BytesIO(raw_bytes)) as img:
        width, height = img.size

    if width < 1 or height < 1:
        raise VisionValidationError("Image dimensions must be at least 1x1 pixel.")
    if (
        width > settings.neuroroute_max_image_dimension
        or height > settings.neuroroute_max_image_dimension
    ):
        raise VisionValidationError(
            f"Image dimensions ({width}x{height}) exceed max edge "
            f"({settings.neuroroute_max_image_dimension}px)."
        )
    if width * height > settings.neuroroute_max_image_pixels:
        raise VisionValidationError(
            f"Image pixel count ({width * height}) exceeds limit "
            f"({settings.neuroroute_max_image_pixels} pixels)."
        )

    return ValidatedImage(
        mime_type=canonical_mime,
        image_format=detected_format,
        width=width,
        height=height,
        size_bytes=size_bytes,
        base64_data=base64.b64encode(raw_bytes).decode("ascii"),
    )


class VisionInput(BaseModel):
    """Input schema for bounded vision handler execution."""

    prompt: str = Field(min_length=1, max_length=4000)
    image_base64: str = Field(min_length=4)
    content_type: str | None = Field(default=None)
    max_tokens: int = Field(default=256, ge=16, le=2048)
    temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = None


class VisionOutput(BaseModel):
    """Output schema for bounded vision analysis."""

    prompt: str
    response: str
    image_format: str
    mime_type: str
    width: int
    height: int
    size_bytes: int
    provider: str
    model_id: str
    finish_reason: str | None = None
    latency_ms: float
    usage: TokenUsage


class VisionHandlerComponent(BaseComponent):
    """Allowlisted vision input validator and multimodal inference component."""

    component_id = "tool.vision_handler"
    category = "vision"
    name = "Bounded Vision Input Handler"
    description = (
        "Validates PNG/JPEG image payloads (bytes, MIME, header integrity, pixel dimensions) "
        "and invokes the verified vision model slot."
    )
    capabilities = ["image_validation", "multimodal_vision", "uses_llm"]
    input_model = VisionInput
    output_model = VisionOutput
    uses_llm = True

    def __init__(
        self,
        *,
        adapter_registry: AdapterRegistry,
        call_guard: ModelCallGuard,
        settings: Settings,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._adapter_registry = adapter_registry
        self._call_guard = call_guard
        self._settings = settings

    def adapter_endpoint(self) -> tuple[str, str, bool] | None:
        adapter = self._adapter_registry.get_adapter("vision")
        return adapter.provider, adapter.base_url, adapter.is_configured()

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, VisionInput)
        try:
            raw_bytes = base64.b64decode(parsed_input.image_base64, validate=True)
        except Exception as exc:
            raise ComponentError(
                "Invalid base64 image encoding.",
                status="rejected",
                error_category="invalid_input",
            ) from exc

        try:
            validated = validate_image_bytes(
                raw_bytes,
                claimed_content_type=parsed_input.content_type,
                settings=self._settings,
            )
        except VisionValidationError as exc:
            raise ComponentError(
                str(exc),
                status="rejected",
                error_category=exc.error_category,
            ) from exc

        adapter = self._adapter_registry.get_adapter("vision")
        request = ModelRequest(
            messages=[ModelMessage(role="user", content=parsed_input.prompt)],
            temperature=parsed_input.temperature,
            max_tokens=parsed_input.max_tokens,
            reasoning_effort=parsed_input.reasoning_effort,
            image_base64=validated.base64_data,
            image_mime_type=validated.mime_type,
        )
        try:
            response, attempts = await self._call_guard.call_adapter(adapter, request)
        except AdapterError as exc:
            status_map = {
                "unconfigured": "unavailable",
                "model_unavailable": "unavailable",
                "timeout": "timeout",
            }
            mapped_status = status_map.get(exc.error_category, "error")
            raise ComponentError(
                exc.message,
                status=mapped_status,  # type: ignore[arg-type]
                error_category=exc.error_category,
                http_attempts=exc.attempts or 0,
                provider=adapter.provider,
                model_id=adapter.model_id,
            ) from exc

        output = VisionOutput(
            prompt=parsed_input.prompt,
            response=response.content,
            image_format=validated.image_format,
            mime_type=validated.mime_type,
            width=validated.width,
            height=validated.height,
            size_bytes=validated.size_bytes,
            provider=response.provider,
            model_id=response.model_id,
            finish_reason=response.finish_reason,
            latency_ms=response.latency_ms,
            usage=response.usage,
        )
        return output, {
            "provider": response.provider,
            "model_id": response.model_id,
            "usage": response.usage,
            "is_model_call": True,
            "http_attempts": attempts,
        }
