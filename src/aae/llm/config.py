"""Typed LLM Gateway configuration & safe server-side settings store."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aae.llm.models import UsageRecord
from aae.llm.ollama import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL
from aae.llm.security import (
    EXTERNAL_DISCLOSED_CATEGORIES,
    EXTERNAL_EXCLUDED_CATEGORIES,
    validate_endpoint_url,
)

DEFAULT_LM_STUDIO_URL = "http://localhost:1234/v1"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

PROVIDER_DEFAULT_URLS: dict[str, str] = {
    "ollama": DEFAULT_OLLAMA_URL,
    "lm_studio": DEFAULT_LM_STUDIO_URL,
    "openai": DEFAULT_OPENAI_BASE_URL,
    "anthropic": DEFAULT_ANTHROPIC_BASE_URL,
    "gemini": DEFAULT_GEMINI_BASE_URL,
    "openrouter": DEFAULT_OPENROUTER_BASE_URL,
    "custom_openai": "",
}

_NON_SECRET_FILENAME = "llm_settings.json"


def _parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _parse_float_env(name: str, default: float | None = None) -> float | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
        return value if value > 0 else default
    except ValueError:
        return default


def _parse_int_env(name: str, default: int | None = None) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
        return value if value > 0 else default
    except ValueError:
        return default


def _parse_endpoint_allowlist() -> list[str]:
    raw = os.environ.get("AAE_ALLOWED_LLM_ENDPOINTS", "").strip()
    endpoints = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    for base in PROVIDER_DEFAULT_URLS.values():
        if base and base not in endpoints:
            endpoints.append(base.rstrip("/"))
    ollama_env = os.environ.get("AAE_OLLAMA_URL", "").strip().rstrip("/")
    if ollama_env and ollama_env not in endpoints:
        endpoints.append(ollama_env)
    lm_env = os.environ.get("AAE_LM_STUDIO_URL", "").strip().rstrip("/")
    if lm_env and lm_env not in endpoints:
        endpoints.append(lm_env)
    custom_env = os.environ.get("AAE_CUSTOM_OPENAI_BASE_URL", "").strip().rstrip("/")
    if custom_env and custom_env not in endpoints:
        endpoints.append(custom_env)
    return endpoints


@dataclass
class GatewaySettings:
    """Server-side LLM Gateway settings (API keys stay strictly in memory/env)."""

    active_provider: str = "ollama"
    active_model: str = DEFAULT_OLLAMA_MODEL
    endpoints: dict[str, str] = field(
        default_factory=lambda: dict(PROVIDER_DEFAULT_URLS)
    )
    models: dict[str, str] = field(default_factory=dict)
    allow_external: bool = False
    fast_budget_s: float = 90.0
    deep_budget_s: float = 120.0
    timeout_s: float = 90.0
    max_output_tokens: int | None = None
    max_tokens_per_request: int | None = None
    max_cost_usd_per_request: float | None = None
    allowed_endpoints: list[str] = field(default_factory=list)
    custom_pricing: dict[str, dict[str, float]] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> GatewaySettings:
        """Build default settings strictly from environment variables."""
        ollama_url = os.environ.get("AAE_OLLAMA_URL", "").strip()
        ollama_model = (
            os.environ.get("AAE_OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL
        )
        lm_url = (
            os.environ.get("AAE_LM_STUDIO_URL", "").strip() or DEFAULT_LM_STUDIO_URL
        )
        lm_model = os.environ.get("AAE_LM_STUDIO_MODEL", "").strip()
        custom_url = os.environ.get("AAE_CUSTOM_OPENAI_BASE_URL", "").strip()

        requested_provider = os.environ.get("AAE_LLM_PROVIDER", "").strip().lower()
        if not requested_provider:
            requested_provider = "ollama" if ollama_url else "disabled"

        endpoints = {
            "ollama": (ollama_url or DEFAULT_OLLAMA_URL).rstrip("/"),
            "lm_studio": lm_url.rstrip("/"),
            "openai": (
                os.environ.get("AAE_OPENAI_BASE_URL", "").strip()
                or DEFAULT_OPENAI_BASE_URL
            ).rstrip("/"),
            "anthropic": (
                os.environ.get("AAE_ANTHROPIC_BASE_URL", "").strip()
                or DEFAULT_ANTHROPIC_BASE_URL
            ).rstrip("/"),
            "gemini": (
                os.environ.get("AAE_GEMINI_BASE_URL", "").strip()
                or DEFAULT_GEMINI_BASE_URL
            ).rstrip("/"),
            "openrouter": (
                os.environ.get("AAE_OPENROUTER_BASE_URL", "").strip()
                or DEFAULT_OPENROUTER_BASE_URL
            ).rstrip("/"),
            "custom_openai": custom_url.rstrip("/"),
        }
        models = {
            "ollama": ollama_model,
            "lm_studio": lm_model,
            "openai": os.environ.get("AAE_OPENAI_MODEL", "").strip(),
            "anthropic": os.environ.get("AAE_ANTHROPIC_MODEL", "").strip(),
            "gemini": os.environ.get("AAE_GEMINI_MODEL", "").strip(),
            "openrouter": os.environ.get("AAE_OPENROUTER_MODEL", "").strip(),
            "custom_openai": os.environ.get("AAE_CUSTOM_OPENAI_MODEL", "").strip(),
        }
        active_model = models.get(requested_provider, "") or ollama_model
        fast_budget = _parse_float_env("AAE_FAST_BUDGET_S", 90.0) or 90.0
        deep_budget = _parse_float_env("AAE_DEEP_BUDGET_S", 120.0) or 120.0

        return cls(
            active_provider=requested_provider,
            active_model=active_model,
            endpoints=endpoints,
            models=models,
            allow_external=_parse_bool_env("AAE_ALLOW_EXTERNAL_LLM", False),
            fast_budget_s=fast_budget,
            deep_budget_s=deep_budget,
            timeout_s=_parse_float_env("AAE_LLM_TIMEOUT_S", fast_budget) or fast_budget,
            max_output_tokens=_parse_int_env("AAE_MAX_OUTPUT_TOKENS", None),
            max_tokens_per_request=_parse_int_env("AAE_MAX_TOKENS_PER_REQUEST", None),
            max_cost_usd_per_request=_parse_float_env(
                "AAE_MAX_COST_USD_PER_REQUEST", None
            ),
            allowed_endpoints=_parse_endpoint_allowlist(),
        )

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize non-secret settings safe to return to the frontend."""
        return {
            "active_provider": self.active_provider,
            "active_model": self.active_model,
            "endpoints": dict(self.endpoints),
            "models": dict(self.models),
            "allow_external": self.allow_external,
            "fast_budget_s": self.fast_budget_s,
            "deep_budget_s": self.deep_budget_s,
            "timeout_s": self.timeout_s,
            "max_output_tokens": self.max_output_tokens,
            "max_tokens_per_request": self.max_tokens_per_request,
            "max_cost_usd_per_request": self.max_cost_usd_per_request,
            "allowed_endpoints": list(self.allowed_endpoints),
            "external_data_policy": {
                "transmitted": list(EXTERNAL_DISCLOSED_CATEGORIES),
                "excluded": list(EXTERNAL_EXCLUDED_CATEGORIES),
            },
        }


def _env_api_keys() -> dict[str, str]:
    mapping = {
        "openai": os.environ.get("AAE_OPENAI_API_KEY", "").strip(),
        "anthropic": os.environ.get("AAE_ANTHROPIC_API_KEY", "").strip(),
        "gemini": os.environ.get("AAE_GEMINI_API_KEY", "").strip(),
        "openrouter": os.environ.get("AAE_OPENROUTER_API_KEY", "").strip(),
        "custom_openai": os.environ.get("AAE_CUSTOM_OPENAI_API_KEY", "").strip(),
        "lm_studio": os.environ.get("AAE_LM_STUDIO_API_KEY", "").strip(),
    }
    return {k: v for k, v in mapping.items() if v}


class SettingsStore:
    """Thread-safe server-side store for non-secret settings and in-memory API keys.

    Non-secret settings persist to ``AAE_CONFIG_DIR`` (when writable) to support
    read-only Docker filesystems gracefully. API keys are NEVER written to disk.
    """

    def __init__(
        self,
        settings: GatewaySettings | None = None,
        *,
        config_dir: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._settings = (
            settings if settings is not None else GatewaySettings.from_env()
        )
        self._api_keys: dict[str, str] = _env_api_keys()
        self._usage_history: list[dict[str, Any]] = []
        raw_dir = (
            str(config_dir)
            if config_dir is not None
            else os.environ.get("AAE_CONFIG_DIR", "").strip()
        )
        self._config_path: Path | None = (
            Path(raw_dir) / _NON_SECRET_FILENAME if raw_dir else None
        )
        self._load_non_secret()

    def _load_non_secret(self) -> None:
        if self._config_path is None or not self._config_path.is_file():
            return
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        with self._lock:
            if isinstance(data.get("active_provider"), str):
                self._settings.active_provider = data["active_provider"]
            if isinstance(data.get("active_model"), str):
                self._settings.active_model = data["active_model"]
            if isinstance(data.get("allow_external"), bool):
                self._settings.allow_external = data["allow_external"]
            for key in ("fast_budget_s", "deep_budget_s", "timeout_s"):
                val = data.get(key)
                if isinstance(val, (int, float)) and val > 0:
                    setattr(self._settings, key, float(val))
            for key in ("max_output_tokens", "max_tokens_per_request"):
                val = data.get(key)
                if isinstance(val, int) and val > 0:
                    setattr(self._settings, key, val)
            if isinstance(data.get("models"), dict):
                for p_id, model_id in data["models"].items():
                    if isinstance(p_id, str) and isinstance(model_id, str):
                        self._settings.models[p_id] = model_id

    def _save_non_secret(self) -> None:
        if self._config_path is None:
            return
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            payload = self._settings.to_public_dict()
            # Ensure no secrets ever enter disk storage.
            payload.pop("api_key", None)
            payload.pop("api_keys", None)
            self._config_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            # Read-only Docker filesystem: safely stay in-memory.
            return

    def get_settings(self) -> GatewaySettings:
        with self._lock:
            return GatewaySettings(
                active_provider=self._settings.active_provider,
                active_model=self._settings.active_model,
                endpoints=dict(self._settings.endpoints),
                models=dict(self._settings.models),
                allow_external=self._settings.allow_external,
                fast_budget_s=self._settings.fast_budget_s,
                deep_budget_s=self._settings.deep_budget_s,
                timeout_s=self._settings.timeout_s,
                max_output_tokens=self._settings.max_output_tokens,
                max_tokens_per_request=self._settings.max_tokens_per_request,
                max_cost_usd_per_request=self._settings.max_cost_usd_per_request,
                allowed_endpoints=list(self._settings.allowed_endpoints),
                custom_pricing={
                    k: dict(v) for k, v in self._settings.custom_pricing.items()
                },
            )

    def get_api_key(self, provider_id: str) -> str | None:
        with self._lock:
            return self._api_keys.get(provider_id)

    def is_api_key_configured(self, provider_id: str) -> bool:
        with self._lock:
            return bool(self._api_keys.get(provider_id))

    def update(self, patch: dict[str, Any]) -> GatewaySettings:
        """Apply validated updates to server settings and in-memory API keys."""
        with self._lock:
            provider_id = patch.get("active_provider")
            if isinstance(provider_id, str) and provider_id.strip():
                self._settings.active_provider = provider_id.strip().lower()
            model = patch.get("active_model")
            if isinstance(model, str):
                self._settings.active_model = model.strip()
                if self._settings.active_provider:
                    self._settings.models[self._settings.active_provider] = (
                        model.strip()
                    )

            endpoint = patch.get("endpoint")
            target_provider = (
                str(patch.get("provider_id") or self._settings.active_provider)
                .strip()
                .lower()
            )
            if isinstance(endpoint, str) and endpoint.strip():
                allow_loopback = target_provider in {"ollama", "lm_studio"}
                validated = validate_endpoint_url(
                    endpoint,
                    allow_loopback=allow_loopback,
                    allowed_endpoints=self._settings.allowed_endpoints,
                )
                self._settings.endpoints[target_provider] = validated

            api_key = patch.get("api_key")
            if isinstance(api_key, str):
                cleaned_key = api_key.strip()
                if cleaned_key:
                    self._api_keys[target_provider] = cleaned_key
            if patch.get("clear_api_key") is True:
                self._api_keys.pop(target_provider, None)

            if isinstance(patch.get("allow_external"), bool):
                self._settings.allow_external = patch["allow_external"]

            for key in ("fast_budget_s", "deep_budget_s", "timeout_s"):
                val = patch.get(key)
                if isinstance(val, (int, float)) and val > 0:
                    setattr(self._settings, key, float(val))

            for key in ("max_output_tokens", "max_tokens_per_request"):
                if key in patch:
                    val = patch[key]
                    if val is None or val == 0:
                        setattr(self._settings, key, None)
                    elif isinstance(val, int) and val > 0:
                        setattr(self._settings, key, val)

            if "max_cost_usd_per_request" in patch:
                val = patch["max_cost_usd_per_request"]
                if val is None or val == 0:
                    self._settings.max_cost_usd_per_request = None
                elif isinstance(val, (int, float)) and val > 0:
                    self._settings.max_cost_usd_per_request = float(val)

            self._save_non_secret()
            return self.get_settings()

    def record_usage(self, record: UsageRecord) -> None:
        with self._lock:
            self._usage_history.append(record.to_dict())
            if len(self._usage_history) > 200:
                self._usage_history = self._usage_history[-200:]

    def usage_summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._usage_history)
        total_calls = sum(int(r.get("llm_calls") or 0) for r in records)
        total_in = sum(int(r.get("input_tokens") or 0) for r in records)
        total_out = sum(int(r.get("output_tokens") or 0) for r in records)
        any_usage_known = any(bool(r.get("usage_known")) for r in records)
        known_costs = [
            float(r["estimated_cost_usd"])
            for r in records
            if r.get("cost_known") and r.get("estimated_cost_usd") is not None
        ]
        all_costs_known = bool(records) and len(known_costs) == len(records)
        return {
            "total_records": len(records),
            "llm_calls": total_calls,
            "input_tokens": total_in if any_usage_known else None,
            "output_tokens": total_out if any_usage_known else None,
            "total_tokens": (total_in + total_out) if any_usage_known else None,
            "estimated_cost_usd": (
                round(sum(known_costs), 6) if all_costs_known else None
            ),
            "cost_known": all_costs_known,
            "recent": records[-20:],
        }
