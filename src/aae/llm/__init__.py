"""Privacy-gated, provider-agnostic LLM Gateway package."""

from aae.llm.adapters import (
    AnthropicProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
)
from aae.llm.config import GatewaySettings, SettingsStore
from aae.llm.gateway import DisabledProvider, LLMGateway, LLMProvider
from aae.llm.models import (
    ConnectionTestResult,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    NormalizedLLMError,
    ProviderCapabilities,
    ProviderConfig,
    SummaryResult,
    UsageRecord,
)
from aae.llm.ollama import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    OllamaProvider,
)
from aae.llm.registry import (
    PROVIDER_SPECS,
    ProviderSpec,
    create_provider,
    create_provider_from_store,
    estimate_cost_usd,
    get_provider_spec,
    list_provider_specs,
)
from aae.llm.sanitizer import (
    build_deterministic_ab_summary,
    build_deterministic_retention_summary,
    build_deterministic_summary,
    sanitize_ab_payload,
    sanitize_report_payload,
    sanitize_retention_payload,
)
from aae.llm.security import (
    EXTERNAL_DISCLOSED_CATEGORIES,
    EXTERNAL_EXCLUDED_CATEGORIES,
    is_provider_call_allowed,
    normalize_http_error,
    redact_secrets,
    validate_endpoint_url,
)

__all__ = [
    "DEFAULT_OLLAMA_MODEL",
    "DEFAULT_OLLAMA_URL",
    "EXTERNAL_DISCLOSED_CATEGORIES",
    "EXTERNAL_EXCLUDED_CATEGORIES",
    "PROVIDER_SPECS",
    "AnthropicProvider",
    "ConnectionTestResult",
    "DisabledProvider",
    "GatewaySettings",
    "GeminiProvider",
    "LLMGateway",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "ModelInfo",
    "NormalizedLLMError",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "ProviderCapabilities",
    "ProviderConfig",
    "ProviderSpec",
    "SettingsStore",
    "SummaryResult",
    "UsageRecord",
    "build_deterministic_ab_summary",
    "build_deterministic_retention_summary",
    "build_deterministic_summary",
    "create_provider",
    "create_provider_from_store",
    "estimate_cost_usd",
    "get_provider_spec",
    "is_provider_call_allowed",
    "list_provider_specs",
    "normalize_http_error",
    "redact_secrets",
    "sanitize_ab_payload",
    "sanitize_report_payload",
    "sanitize_retention_payload",
    "validate_endpoint_url",
]
