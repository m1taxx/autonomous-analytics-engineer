"""Shared upload safety, parsing, allowlist, and LLM helpers for AAE API."""

import json
import os
import tempfile
import urllib.request
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile

from aae.cli_helpers import summary_to_dict
from aae.llm import DisabledProvider, LLMGateway, LLMProvider, OllamaProvider
from aae.llm.ollama import DEFAULT_OLLAMA_MODEL

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".csv", ".xlsx", ".parquet"})
DB_EXTENSIONS: frozenset[str] = frozenset({".db", ".sqlite", ".sqlite3"})
DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_SQL_ROWS = 500
_READ_CHUNK_BYTES = 1024 * 1024


def validate_upload_extension(filename: str | None) -> str:
    """Return the lowercased allowed extension (.csv, .xlsx, .parquet) or raise 400."""
    if not filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a name.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{suffix}'. Allowed: {allowed}.",
        )
    return suffix


def normalize_allowed_dbs(
    allowed_dbs: Mapping[str, str | Path] | None,
) -> dict[str, Path]:
    """Validate and canonicalize an alias -> SQLite path allowlist mapping."""
    if not allowed_dbs:
        return {}
    result: dict[str, Path] = {}
    for raw_alias, raw_path in allowed_dbs.items():
        alias = str(raw_alias).strip()
        if not alias:
            continue
        candidate = Path(raw_path).resolve(strict=False)
        if (
            candidate.exists()
            and candidate.is_file()
            and candidate.suffix.lower() in DB_EXTENSIONS
        ):
            result[alias] = candidate.resolve(strict=True)
    return result


def parse_allowed_dbs(raw_value: str | None) -> dict[str, Path]:
    """Parse AAE_ALLOWED_DBS ('alias=path,alias2=path2') into a safe allowlist."""
    if not raw_value or not raw_value.strip():
        return {}
    parsed: dict[str, str] = {}
    for entry in raw_value.split(","):
        item = entry.strip()
        if not item or "=" not in item:
            continue
        alias, raw_path = item.split("=", 1)
        alias = alias.strip()
        raw_path = raw_path.strip()
        if alias and raw_path:
            parsed[alias] = raw_path
    return normalize_allowed_dbs(parsed)


def build_server_llm_provider_factory() -> Callable[[], LLMProvider]:
    """Build an LLM provider factory strictly from server environment variables."""
    ollama_url = os.environ.get("AAE_OLLAMA_URL", "").strip()
    if not ollama_url:
        return DisabledProvider
    model = os.environ.get("AAE_OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL
    return lambda: OllamaProvider(base_url=ollama_url, model=model)


def local_llm_status(factory: Callable[[], LLMProvider]) -> dict[str, Any]:
    """Probe only the configured local provider without generating or exposing URLs."""
    provider = factory()
    result = {"provider": provider.name, "model": provider.model, "status": "unknown"}
    if isinstance(provider, DisabledProvider):
        return {**result, "status": "disabled"}
    if not isinstance(provider, OllamaProvider):
        return result
    try:
        with urllib.request.urlopen(
            f"{provider.base_url}/api/tags", timeout=3
        ) as response:
            payload = json.loads(response.read(1_048_576))
        model_names = {
            item.get("name")
            for item in payload.get("models", [])
            if isinstance(item, dict)
        }
        available = provider.model in model_names or (
            ":" not in provider.model and f"{provider.model}:latest" in model_names
        )
        return {**result, "status": "ready" if available else "model_missing"}
    except (OSError, ValueError, AttributeError, TypeError):
        return {**result, "status": "unreachable"}


@asynccontextmanager
async def save_upload_tempfile(
    upload: UploadFile,
    *,
    max_upload_bytes: int,
) -> AsyncIterator[Path]:
    """Stream an upload into an isolated temp directory with a strict size cap."""
    suffix = validate_upload_extension(upload.filename)
    total_bytes = 0

    with tempfile.TemporaryDirectory(prefix="aae_api_") as tmp_dir:
        temp_path = Path(tmp_dir) / f"upload{suffix}"
        try:
            with temp_path.open("wb") as handle:
                while True:
                    chunk = await upload.read(_READ_CHUNK_BYTES)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_upload_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=(
                                "Uploaded file exceeds maximum allowed size of "
                                f"{max_upload_bytes} bytes."
                            ),
                        )
                    handle.write(chunk)
            yield temp_path
        finally:
            await upload.close()


def attach_optional_summary(
    payload: dict[str, Any],
    *,
    summarize: bool,
    gateway_method: str,
    llm_provider_factory: Callable[[], LLMProvider] | None = None,
    allow_external: bool = False,
    on_usage: Callable[[Any], None] | None = None,
    max_tokens_per_request: int | None = None,
    max_cost_usd_per_request: float | None = None,
    custom_pricing: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Optionally attach an allowlist-sanitized LLM summary (with fallback)."""
    if not summarize:
        return payload

    provider = (
        llm_provider_factory()
        if llm_provider_factory is not None
        else DisabledProvider()
    )
    gateway = LLMGateway(
        provider,
        on_usage=on_usage,
        max_tokens_per_request=max_tokens_per_request,
        max_cost_usd_per_request=max_cost_usd_per_request,
        custom_pricing=custom_pricing,
    )
    summarize_fn = getattr(gateway, gateway_method)
    summary_result = summarize_fn(payload, allow_external=allow_external)

    enriched = dict(payload)
    enriched["summary"] = summary_to_dict(summary_result)
    return enriched
