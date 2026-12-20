"""SSRF protection, redirect blocking, secret redaction & consent policy."""

from __future__ import annotations

import ipaddress
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from typing import Any

from aae.llm.models import NormalizedLLMError

# Metadata / link-local endpoints that must never be contacted by LLM adapters.
_BLOCKED_HOSTS: frozenset[str] = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "169.254.169.254",
        "100.100.100.200",
        "0.0.0.0",
    }
)

_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"(sk-[A-Za-z0-9._\-]{10,})"),
    re.compile(r"(AIza[A-Za-z0-9._\-]{10,})"),
    re.compile(r"([?&](?:api_?key|key|token)=)[^&\s]+", re.IGNORECASE),
    re.compile(r"(x-api-key[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}]+", re.IGNORECASE),
    re.compile(r"(x-goog-api-key[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}]+", re.IGNORECASE),
)

# Data categories disclosed to users before allowing external cloud calls.
EXTERNAL_DISCLOSED_CATEGORIES: tuple[str, ...] = (
    "dataset_schema_and_column_names",
    "aggregate_statistics_and_metrics",
    "data_quality_findings_and_anomalies",
    "evidence_references",
    "user_question_and_recent_chat_context",
)
EXTERNAL_EXCLUDED_CATEGORIES: tuple[str, ...] = (
    "raw_dataset_rows",
    "local_filesystem_paths",
    "api_keys_and_credentials",
    "arbitrary_code_or_shell_commands",
)


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact API keys, bearer tokens, and query-string credentials from text."""
    result = str(text or "")
    for secret in extra_secrets:
        s = (secret or "").strip()
        if len(s) >= 6:
            result = result.replace(s, "[REDACTED]")
    result = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", result)
    result = _SECRET_PATTERNS[1].sub("[REDACTED]", result)
    result = _SECRET_PATTERNS[2].sub("[REDACTED]", result)
    result = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]", result)
    result = _SECRET_PATTERNS[4].sub(r"\1[REDACTED]", result)
    result = _SECRET_PATTERNS[5].sub(r"\1[REDACTED]", result)
    return result


def _normalize_origin(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def _is_link_local_or_metadata(host: str) -> bool:
    low = host.lower().strip("[]")
    if low in _BLOCKED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(low)
        return ip.is_link_local or ip.is_unspecified or ip.is_multicast
    except ValueError:
        return False


def validate_endpoint_url(
    url: str,
    *,
    allow_loopback: bool = False,
    allowed_endpoints: Iterable[str] | None = None,
) -> str:
    """Validate an LLM endpoint URL against SSRF rules and an explicit allowlist."""
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise NormalizedLLMError("Endpoint URL must not be empty.", code="ssrf_blocked")
    parsed = urllib.parse.urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise NormalizedLLMError(
            f"Disallowed URL scheme '{scheme}'. Only http and https are allowed.",
            code="ssrf_blocked",
        )
    if parsed.username or parsed.password:
        raise NormalizedLLMError(
            "Embedded credentials in endpoint URLs are not allowed.",
            code="ssrf_blocked",
        )
    host = (parsed.hostname or "").lower().strip("[]")
    if not host:
        raise NormalizedLLMError(
            "Endpoint URL must include a valid hostname.", code="ssrf_blocked"
        )
    if _is_link_local_or_metadata(host):
        raise NormalizedLLMError(
            f"Endpoint host '{host}' is blocked by SSRF policy.",
            code="ssrf_blocked",
        )
    if host in _LOOPBACK_HOSTS and not allow_loopback:
        # Loopback is permitted only when explicitly allowlisted.
        allowed_origins = {
            _normalize_origin(ep) for ep in (allowed_endpoints or ()) if ep.strip()
        }
        if _normalize_origin(cleaned) not in allowed_origins:
            raise NormalizedLLMError(
                f"Loopback host '{host}' is not allowed for this provider.",
                code="ssrf_blocked",
            )
    if allowed_endpoints is not None:
        allowed_list = [
            ep.strip().rstrip("/") for ep in allowed_endpoints if ep.strip()
        ]
        if allowed_list:
            origin = _normalize_origin(cleaned)
            allowed_origins = {_normalize_origin(ep) for ep in allowed_list}
            if origin not in allowed_origins:
                raise NormalizedLLMError(
                    f"Endpoint origin '{origin}' is not in the server allowlist.",
                    code="ssrf_blocked",
                )
    return cleaned


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject HTTP redirects so allowlisted endpoints cannot pivot to internal IPs."""

    def redirect_request(  # type: ignore[override]
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        raise NormalizedLLMError(
            f"HTTP redirect ({code}) blocked by SSRF policy.",
            code="ssrf_blocked",
            status_code=code,
        )


def safe_urlopen(request: urllib.request.Request, *, timeout: float) -> Any:
    """Open an HTTP request with redirects strictly disabled."""
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return opener.open(request, timeout=timeout)


def is_provider_call_allowed(
    provider: Any,
    *,
    allow_external: bool = False,
) -> tuple[bool, str | None]:
    """Unified external-generation consent gate across all agentic paths."""
    if provider is None:
        return False, "LLM provider is disabled."
    if getattr(provider, "name", "") == "disabled":
        return False, "LLM provider is disabled."
    if getattr(provider, "is_external", False) and not allow_external:
        return (
            False,
            "External LLM provider blocked: explicit user consent "
            "(allow_external=true) is required before sending sanitized context.",
        )
    return True, None


def normalize_http_error(
    exc: Exception,
    *,
    provider_name: str,
    secret_values: Iterable[str] = (),
) -> NormalizedLLMError:
    """Normalize HTTP, timeout, and transport errors into stable redacted codes."""
    if isinstance(exc, NormalizedLLMError):
        return exc
    if isinstance(exc, urllib.error.HTTPError):
        code_num = exc.code
        try:
            body_preview = exc.read(512).decode("utf-8", errors="replace")
        except Exception:
            body_preview = ""
        detail = redact_secrets(
            body_preview.strip() or str(exc.reason), extra_secrets=secret_values
        )[:240]
        if code_num in {401, 403}:
            return NormalizedLLMError(
                f"{provider_name} authentication failed (HTTP {code_num}): {detail}",
                code="auth_error",
                status_code=code_num,
            )
        if code_num == 429:
            return NormalizedLLMError(
                f"{provider_name} rate limit exceeded (HTTP 429): {detail}",
                code="rate_limit",
                status_code=429,
                retryable=True,
            )
        if code_num in {408, 504}:
            return NormalizedLLMError(
                f"{provider_name} timed out (HTTP {code_num}): {detail}",
                code="timeout",
                status_code=code_num,
                retryable=True,
            )
        if code_num >= 500:
            return NormalizedLLMError(
                f"{provider_name} server error (HTTP {code_num}): {detail}",
                code="provider_error",
                status_code=code_num,
                retryable=True,
            )
        return NormalizedLLMError(
            f"{provider_name} returned HTTP {code_num}: {detail}",
            code="provider_error",
            status_code=code_num,
        )
    if isinstance(exc, TimeoutError):
        safe_msg = redact_secrets(str(exc), secret_values)
        return NormalizedLLMError(
            f"{provider_name} request timed out: {safe_msg}",
            code="timeout",
            retryable=True,
        )
    if isinstance(exc, urllib.error.URLError):
        if isinstance(exc.reason, TimeoutError):
            return NormalizedLLMError(
                f"{provider_name} request timed out: "
                f"{redact_secrets(str(exc.reason), secret_values)}",
                code="timeout",
                retryable=True,
            )
        return NormalizedLLMError(
            f"{provider_name} is unreachable: "
            f"{redact_secrets(str(exc.reason), secret_values)}",
            code="unreachable",
            retryable=True,
        )
    return NormalizedLLMError(
        f"{provider_name} error ({type(exc).__name__}): "
        f"{redact_secrets(str(exc), secret_values)}",
        code="provider_error",
    )
