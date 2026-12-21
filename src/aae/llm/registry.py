"""Provider registry, factory, capabilities metadata, and honest cost estimation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aae.llm.adapters import (
    AnthropicProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
)
from aae.llm.config import PROVIDER_DEFAULT_URLS, SettingsStore
from aae.llm.gateway import DisabledProvider, LLMProvider
from aae.llm.models import NormalizedLLMError, ProviderCapabilities
from aae.llm.ollama import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL, OllamaProvider


@dataclass(frozen=True)
class ProviderSpec:
    """Static registry descriptor for a supported LLM provider."""

    id: str
    display_name: str
    is_external: bool
    default_url: str
    capabilities: ProviderCapabilities
    description: str

    def to_dict(
        self,
        *,
        endpoint: str | None = None,
        model: str | None = None,
        api_key_configured: bool = False,
        allowed_endpoints: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "is_external": self.is_external,
            "default_url": self.default_url,
            "endpoint": endpoint if endpoint is not None else self.default_url,
            "model": model or "",
            "api_key_configured": api_key_configured,
            "capabilities": self.capabilities.to_dict(),
            "description": self.description,
            "allowed_endpoints": list(allowed_endpoints or []),
        }


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "ollama": ProviderSpec(
        id="ollama",
        display_name="Ollama (Local)",
        is_external=False,
        default_url=DEFAULT_OLLAMA_URL,
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=False,
            json_mode=False,
            is_local=True,
            requires_api_key=False,
            supports_custom_endpoint=True,
        ),
        description="Local Ollama runtime using /api/generate and /api/tags.",
    ),
    "lm_studio": ProviderSpec(
        id="lm_studio",
        display_name="LM Studio (Local)",
        is_external=False,
        default_url=PROVIDER_DEFAULT_URLS["lm_studio"],
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=True,
            requires_api_key=False,
            supports_custom_endpoint=True,
        ),
        description="Local LM Studio OpenAI-compatible server (/v1).",
    ),
    "openai": ProviderSpec(
        id="openai",
        display_name="OpenAI API",
        is_external=True,
        default_url=PROVIDER_DEFAULT_URLS["openai"],
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        ),
        description="OpenAI Chat Completions API (api.openai.com/v1).",
    ),
    "anthropic": ProviderSpec(
        id="anthropic",
        display_name="Anthropic API",
        is_external=True,
        default_url=PROVIDER_DEFAULT_URLS["anthropic"],
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=False,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        ),
        description="Anthropic Messages API (/v1/messages).",
    ),
    "gemini": ProviderSpec(
        id="gemini",
        display_name="Google Gemini API",
        is_external=True,
        default_url=PROVIDER_DEFAULT_URLS["gemini"],
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        ),
        description="Google AI Studio Gemini REST API (v1beta).",
    ),
    "openrouter": ProviderSpec(
        id="openrouter",
        display_name="OpenRouter",
        is_external=True,
        default_url=PROVIDER_DEFAULT_URLS["openrouter"],
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=False,
            requires_api_key=True,
            supports_custom_endpoint=False,
        ),
        description="Unified OpenAI-compatible router across cloud models.",
    ),
    "custom_openai": ProviderSpec(
        id="custom_openai",
        display_name="Custom OpenAI-Compatible",
        is_external=True,
        default_url="",
        capabilities=ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=True,
            json_mode=True,
            is_local=False,
            requires_api_key=False,
            supports_custom_endpoint=True,
        ),
        description="Server-allowlisted custom OpenAI-compatible endpoint.",
    ),
}


def list_provider_specs() -> list[ProviderSpec]:
    """Return all registered provider specs in canonical UI order."""
    return list(PROVIDER_SPECS.values())


def get_provider_spec(provider_id: str) -> ProviderSpec | None:
    return PROVIDER_SPECS.get((provider_id or "").strip().lower())


def estimate_cost_usd(
    *,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    usage_known: bool,
    provider_cost: float | None = None,
    provider_cost_known: bool = False,
    custom_pricing: dict[str, dict[str, float]] | None = None,
) -> tuple[float | None, bool]:
    """Estimate USD cost honestly; return (None, False) whenever pricing is unknown."""
    if provider_cost_known and provider_cost is not None:
        return float(provider_cost), True
    if provider in {"ollama", "lm_studio", "disabled"}:
        return 0.0, True
    if not usage_known:
        return None, False
    pricing_map = custom_pricing or {}
    tariff = pricing_map.get(f"{provider}:{model}") or pricing_map.get(model)
    if not isinstance(tariff, dict):
        return None, False
    in_per_m = tariff.get("input_per_1m")
    out_per_m = tariff.get("output_per_1m")
    if in_per_m is None or out_per_m is None:
        return None, False
    total = (input_tokens / 1_000_000.0) * float(in_per_m) + (
        output_tokens / 1_000_000.0
    ) * float(out_per_m)
    return total, True


def create_provider(
    provider_id: str,
    *,
    model: str = "",
    base_url: str | None = None,
    api_key: str | None = None,
    max_output_tokens: int | None = None,
    allowed_endpoints: list[str] | None = None,
) -> LLMProvider:
    """Instantiate a typed LLM provider adapter from registry metadata."""
    pid = (provider_id or "").strip().lower()
    if pid in {"", "disabled", "none"}:
        return DisabledProvider()

    spec = get_provider_spec(pid)
    if spec is None:
        raise NormalizedLLMError(
            f"Unsupported LLM provider '{provider_id}'.", code="provider_error"
        )

    resolved_url = (base_url or spec.default_url).strip()
    if pid == "ollama":
        return OllamaProvider(
            base_url=resolved_url or DEFAULT_OLLAMA_URL,
            model=(model or DEFAULT_OLLAMA_MODEL).strip(),
            allowed_endpoints=allowed_endpoints,
        )
    if pid in {"lm_studio", "openai", "openrouter", "custom_openai"}:
        return OpenAICompatibleProvider(
            provider_id=pid,
            model=model.strip(),
            base_url=resolved_url,
            api_key=api_key,
            is_external=spec.is_external,
            max_output_tokens=max_output_tokens,
            allowed_endpoints=allowed_endpoints,
            capabilities=spec.capabilities,
        )
    if pid == "anthropic":
        return AnthropicProvider(
            model=model.strip(),
            base_url=resolved_url,
            api_key=api_key,
            max_output_tokens=max_output_tokens,
            allowed_endpoints=allowed_endpoints,
        )
    if pid == "gemini":
        return GeminiProvider(
            model=model.strip(),
            base_url=resolved_url,
            api_key=api_key,
            max_output_tokens=max_output_tokens,
            allowed_endpoints=allowed_endpoints,
        )
    raise NormalizedLLMError(
        f"Provider factory has no adapter for '{pid}'.", code="provider_error"
    )


def create_provider_from_store(store: SettingsStore) -> LLMProvider:
    """Create the currently active provider instance from a SettingsStore."""
    cfg = store.get_settings()
    pid = cfg.active_provider
    if pid in {"", "disabled", "none"}:
        return DisabledProvider()
    return create_provider(
        pid,
        model=cfg.active_model or cfg.models.get(pid, ""),
        base_url=cfg.endpoints.get(pid) or PROVIDER_DEFAULT_URLS.get(pid, ""),
        api_key=store.get_api_key(pid),
        max_output_tokens=cfg.max_output_tokens,
        allowed_endpoints=cfg.allowed_endpoints,
    )
