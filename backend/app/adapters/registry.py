"""Registry resolving configured model slots to provider-independent adapters."""

import asyncio
from dataclasses import dataclass

import httpx
from pydantic import BaseModel

from app.adapters.base import BaseModelAdapter, ConnectivityResult
from app.adapters.gemini import GeminiAdapter
from app.adapters.ollama import OllamaAdapter
from app.adapters.openai_compatible import OpenAICompatibleAdapter
from app.core.config import ModelSlotName, ProviderKind, Settings

MODEL_SLOTS: tuple[ModelSlotName, ...] = ("lightweight", "advanced", "vision", "verifier")


class SlotStatus(BaseModel):
    """Safe non-secret configuration view of a model slot."""

    slot: ModelSlotName
    provider: ProviderKind
    model_id: str
    base_url: str
    has_api_key: bool
    configured: bool
    missing_reason: str | None = None


_DEFAULT_BASE_URLS: dict[ProviderKind, str] = {
    "openai_compatible": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "ollama": "http://localhost:11434",
}


@dataclass(frozen=True)
class _SlotSpec:
    slot: ModelSlotName
    provider: ProviderKind
    model_id: str
    base_url: str
    api_key: str | None


class AdapterRegistry:
    """Builds and manages configured AI model adapters for all NeuroRoute slots."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._adapters: dict[ModelSlotName, BaseModelAdapter] = {}
        self._build_adapters()

    def _resolve_base_url(self, slot: ModelSlotName, provider: ProviderKind) -> str:
        base_url_field = f"neuroroute_{slot}_base_url"
        explicit = base_url_field in self._settings.model_fields_set
        configured_url = str(getattr(self._settings, base_url_field)).strip()
        if explicit and configured_url:
            return configured_url
        if provider == "ollama":
            return self._settings.ollama_base_url
        if not explicit:
            return _DEFAULT_BASE_URLS[provider]
        return configured_url

    def _slot_specs(self) -> list[_SlotSpec]:
        s = self._settings
        specs: list[_SlotSpec] = []
        for slot in MODEL_SLOTS:
            provider: ProviderKind = getattr(s, f"neuroroute_{slot}_provider")
            model_id: str = getattr(s, f"neuroroute_{slot}_model_id")
            api_key_env: str = getattr(s, f"neuroroute_{slot}_api_key_env")
            direct_secret = getattr(s, f"neuroroute_{slot}_api_key")
            specs.append(
                _SlotSpec(
                    slot=slot,
                    provider=provider,
                    model_id=model_id,
                    base_url=self._resolve_base_url(slot, provider),
                    api_key=s.resolve_provider_key(api_key_env, direct_secret),
                )
            )
        return specs

    def _create_adapter(self, spec: _SlotSpec) -> BaseModelAdapter:
        adapter_cls_map: dict[ProviderKind, type[BaseModelAdapter]] = {
            "openai_compatible": OpenAICompatibleAdapter,
            "gemini": GeminiAdapter,
            "ollama": OllamaAdapter,
        }
        adapter_cls = adapter_cls_map[spec.provider]
        return adapter_cls(
            slot=spec.slot,
            model_id=spec.model_id,
            base_url=spec.base_url,
            api_key=spec.api_key,
            timeout_seconds=self._settings.neuroroute_request_timeout_seconds,
            transport=self._transport,
        )

    def _build_adapters(self) -> None:
        self._adapters = {spec.slot: self._create_adapter(spec) for spec in self._slot_specs()}

    def get_adapter(self, slot: ModelSlotName) -> BaseModelAdapter:
        """Return the adapter instance assigned to the given model slot."""
        return self._adapters[slot]

    def list_statuses(self) -> list[SlotStatus]:
        """Return non-secret configuration status for every registered slot."""
        statuses: list[SlotStatus] = []
        for slot in MODEL_SLOTS:
            adapter = self._adapters[slot]
            statuses.append(
                SlotStatus(
                    slot=slot,
                    provider=adapter.provider,
                    model_id=adapter.model_id,
                    base_url=adapter.base_url,
                    has_api_key=bool(adapter.api_key),
                    configured=adapter.is_configured(),
                    missing_reason=adapter.missing_configuration_reason(),
                )
            )
        return statuses

    async def test_connectivity(
        self,
        slot: ModelSlotName | None = None,
        prompt: str = "Reply with OK.",
    ) -> list[ConnectivityResult]:
        """Execute real connectivity checks for one slot or all slots concurrently."""
        target_slots = (slot,) if slot is not None else MODEL_SLOTS
        tasks = [self._adapters[item].check_connectivity(prompt=prompt) for item in target_slots]
        results = await asyncio.gather(*tasks)
        return list(results)
