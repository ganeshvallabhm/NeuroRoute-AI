"""Typed component wrappers integrating Phase 0 AI model adapters into the registry."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.adapters.base import AdapterError, ModelMessage, ModelRequest, ModelResponse, TokenUsage
from app.adapters.registry import AdapterRegistry
from app.components.base import BaseComponent, ComponentError
from app.components.registry import ComponentRegistry
from app.core.config import ModelSlotName, Settings
from app.engine.estimator import ComplexityEstimatorComponent
from app.services.reliability import ModelCallGuard
from app.tools.calculator import CalculatorComponent
from app.tools.ingestion import DocumentIngestionComponent, DocumentIngestionService
from app.tools.retriever import TfidfRetrieverComponent
from app.tools.vision import VisionHandlerComponent
from sqlalchemy.orm import Session, sessionmaker


class ModelTextInput(BaseModel):
    """Input schema for text/vision generation through an allowlisted model slot."""

    prompt: str = Field(min_length=1, max_length=8000)
    system_prompt: str | None = Field(default=None, max_length=2000)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=256, ge=1, le=4096)
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = None


class ModelTextOutput(BaseModel):
    """Normalized output schema from a model slot component."""

    slot: ModelSlotName
    provider: str
    model_id: str
    content: str
    finish_reason: str | None = None
    latency_ms: float
    usage: TokenUsage


class VerifierInput(BaseModel):
    """Input schema for running a separate verification pass over a candidate answer."""

    query: str = Field(min_length=1, max_length=8000)
    candidate_answer: str = Field(min_length=1, max_length=8000)
    evidence: str | None = Field(default=None, max_length=8000)
    max_tokens: int = Field(default=96, ge=32, le=1024)
    reasoning_effort: Literal["minimal", "low", "medium", "high"] | None = "minimal"


class VerifierOutput(BaseModel):
    """Structured output returned by the separate model verification pass."""

    slot: Literal["verifier"] = "verifier"
    provider: str
    model_id: str
    verdict_text: str
    candidate_answer: str
    verified_flag: bool | None = None
    finish_reason: str | None = None
    latency_ms: float
    usage: TokenUsage


def _map_adapter_error(
    exc: AdapterError,
    *,
    provider: str | None = None,
    model_id: str | None = None,
) -> ComponentError:
    if exc.error_category in {"unconfigured", "model_unavailable"}:
        status: Literal["error", "timeout", "unavailable", "rejected"] = "unavailable"
    elif exc.error_category == "timeout":
        status = "timeout"
    else:
        status = "error"
    return ComponentError(
        exc.message,
        status=status,
        error_category=exc.error_category,
        http_attempts=exc.attempts or 0,
        provider=provider,
        model_id=model_id,
    )


async def _execute_guarded_slot(
    *,
    adapter_registry: AdapterRegistry,
    call_guard: ModelCallGuard,
    slot: ModelSlotName,
    request: ModelRequest,
) -> tuple[ModelResponse, int]:
    adapter = adapter_registry.get_adapter(slot)
    try:
        return await call_guard.call_adapter(adapter, request)
    except AdapterError as exc:
        mapped = _map_adapter_error(
            exc,
            provider=adapter.provider,
            model_id=adapter.model_id,
        )
        raise mapped from exc


class ModelSlotComponent(BaseComponent):
    """Registered component wrapping lightweight, advanced, or vision model slots."""

    category = "model"
    input_model = ModelTextInput
    output_model = ModelTextOutput
    uses_llm = True

    def __init__(
        self,
        *,
        slot: Literal["lightweight", "advanced", "vision"],
        component_id: str,
        name: str,
        description: str,
        capabilities: list[str],
        adapter_registry: AdapterRegistry,
        call_guard: ModelCallGuard,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self.slot: Literal["lightweight", "advanced", "vision"] = slot
        self.component_id = component_id
        self.name = name
        self.description = description
        self.capabilities = capabilities
        self._adapter_registry = adapter_registry
        self._call_guard = call_guard

    def adapter_endpoint(self) -> tuple[str, str, bool] | None:
        adapter = self._adapter_registry.get_adapter(self.slot)
        return adapter.provider, adapter.base_url, adapter.is_configured()

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, ModelTextInput)
        messages: list[ModelMessage] = []
        if parsed_input.system_prompt:
            messages.append(ModelMessage(role="system", content=parsed_input.system_prompt))
        messages.append(ModelMessage(role="user", content=parsed_input.prompt))

        response, attempts = await _execute_guarded_slot(
            adapter_registry=self._adapter_registry,
            call_guard=self._call_guard,
            slot=self.slot,
            request=ModelRequest(
                messages=messages,
                temperature=parsed_input.temperature,
                max_tokens=parsed_input.max_tokens,
                reasoning_effort=parsed_input.reasoning_effort,
            ),
        )
        output = ModelTextOutput(
            slot=self.slot,
            provider=response.provider,
            model_id=response.model_id,
            content=response.content,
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


class VerifierModelComponent(BaseComponent):
    """Registered component performing a separate verification pass via verifier model slot."""

    component_id = "model.verifier"
    category = "verifier"
    name = "Task Verification Model"
    description = (
        "Executes an independent verification pass checking whether a candidate answer "
        "is consistent with the query and provided evidence."
    )
    capabilities = ["verification", "grounding_check", "uses_llm"]
    input_model = VerifierInput
    output_model = VerifierOutput
    uses_llm = True

    def __init__(
        self,
        *,
        adapter_registry: AdapterRegistry,
        call_guard: ModelCallGuard,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(timeout_seconds=timeout_seconds)
        self._adapter_registry = adapter_registry
        self._call_guard = call_guard

    def adapter_endpoint(self) -> tuple[str, str, bool] | None:
        adapter = self._adapter_registry.get_adapter("verifier")
        return adapter.provider, adapter.base_url, adapter.is_configured()

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, VerifierInput)
        evidence_block = (
            f"\nSupporting Evidence:\n{parsed_input.evidence}"
            if parsed_input.evidence
            else "\nSupporting Evidence: None provided."
        )
        prompt = (
            "Verify whether the candidate answer accurately addresses the query and stays "
            "consistent with the evidence. Start your reply with 'PASS:' or 'FAIL:' followed "
            "by one brief sentence.\n"
            f"Query: {parsed_input.query}\n"
            f"Candidate Answer: {parsed_input.candidate_answer}"
            f"{evidence_block}"
        )
        response, attempts = await _execute_guarded_slot(
            adapter_registry=self._adapter_registry,
            call_guard=self._call_guard,
            slot="verifier",
            request=ModelRequest(
                messages=[ModelMessage(role="user", content=prompt)],
                temperature=0.0,
                max_tokens=parsed_input.max_tokens,
                reasoning_effort=parsed_input.reasoning_effort,
            ),
        )
        upper = response.content.strip().upper()
        verified_flag: bool | None = None
        if re.search(r"^\W*(PASS)\b", upper):
            verified_flag = True
        elif re.search(r"^\W*(FAIL)\b", upper):
            verified_flag = False

        output = VerifierOutput(
            provider=response.provider,
            model_id=response.model_id,
            verdict_text=response.content,
            candidate_answer=parsed_input.candidate_answer,
            verified_flag=verified_flag,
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


def build_component_registry(
    *,
    settings: Settings,
    session_factory: sessionmaker[Session],
    adapter_registry: AdapterRegistry,
    call_guard: ModelCallGuard,
    ingestion_service: DocumentIngestionService,
) -> ComponentRegistry:
    """Construct the Phase 1 allowlisted ComponentRegistry."""
    registry = ComponentRegistry()
    timeout = settings.neuroroute_request_timeout_seconds

    registry.register(CalculatorComponent(timeout_seconds=2.0))
    registry.register(DocumentIngestionComponent(ingestion_service, timeout_seconds=10.0))
    registry.register(TfidfRetrieverComponent(session_factory=session_factory, timeout_seconds=5.0))
    registry.register(
        VisionHandlerComponent(
            adapter_registry=adapter_registry,
            call_guard=call_guard,
            settings=settings,
            timeout_seconds=timeout,
        )
    )
    registry.register(ComplexityEstimatorComponent(timeout_seconds=2.0))
    registry.register(
        ModelSlotComponent(
            slot="lightweight",
            component_id="model.lightweight",
            name="Lightweight Text Model",
            description="Fast low-cost model slot suited for simple lookups and short responses.",
            capabilities=["text_generation", "fast_inference", "uses_llm"],
            adapter_registry=adapter_registry,
            call_guard=call_guard,
            timeout_seconds=timeout,
        )
    )
    registry.register(
        ModelSlotComponent(
            slot="advanced",
            component_id="model.advanced",
            name="Advanced Reasoning Model",
            description="Stronger reasoning model slot for multi-step analysis and escalation.",
            capabilities=["text_generation", "reasoning_llm", "uses_llm"],
            adapter_registry=adapter_registry,
            call_guard=call_guard,
            timeout_seconds=timeout,
        )
    )
    registry.register(
        ModelSlotComponent(
            slot="vision",
            component_id="model.vision",
            name="Vision Model Slot",
            description="Multimodal model slot for image-grounded prompts.",
            capabilities=["multimodal_vision", "uses_llm"],
            adapter_registry=adapter_registry,
            call_guard=call_guard,
            timeout_seconds=timeout,
        )
    )
    registry.register(
        VerifierModelComponent(
            adapter_registry=adapter_registry,
            call_guard=call_guard,
            timeout_seconds=timeout,
        )
    )
    return registry
