"""Shared upload safety, parsing, and optional summary helpers for AAE API."""

import tempfile
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile

from aae.cli_helpers import summary_to_dict
from aae.llm import DisabledProvider, LLMGateway, LLMProvider

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".csv", ".xlsx"})
DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_READ_CHUNK_BYTES = 1024 * 1024


def validate_upload_extension(filename: str | None) -> str:
    """Return the lowercased allowed extension (.csv or .xlsx) or raise 400."""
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
) -> dict[str, Any]:
    """Optionally attach an allowlist-sanitized LLM summary (with fallback)."""
    if not summarize:
        return payload

    provider = (
        llm_provider_factory()
        if llm_provider_factory is not None
        else DisabledProvider()
    )
    gateway = LLMGateway(provider)
    summarize_fn = getattr(gateway, gateway_method)
    summary_result = summarize_fn(payload)

    enriched = dict(payload)
    enriched["summary"] = summary_to_dict(summary_result)
    return enriched
