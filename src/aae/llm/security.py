"""SSRF protection, redirect blocking, secret redaction, sanitization & limits."""

from __future__ import annotations

import ipaddress
import json
import re
import threading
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

_FORBIDDEN_EXTERNAL_KEYS: frozenset[str] = frozenset(
    {
        "rows",
        "sample_rows",
        "sample_values",
        "raw_rows",
        "raw_emails",
        "sample_records",
        "records",
        "file_path",
        "local_path",
        "api_key",
        "password",
        "token",
        "secret",
        "authorization",
    }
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


def sanitize_external_llm_payload(value: Any) -> Any:
    """Recursively strip raw records, sample values, paths & secrets for cloud calls."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in _FORBIDDEN_EXTERNAL_KEYS:
                continue
            cleaned[key_str] = sanitize_external_llm_payload(v)
        return cleaned
    if isinstance(value, list):
        return [sanitize_external_llm_payload(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_external_llm_payload(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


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


def is_external_endpoint(url: str | None) -> bool:
    """Return True if an endpoint URL targets a non-loopback host."""
    if not url or not str(url).strip():
        return False
    parsed = urllib.parse.urlparse(str(url).strip())
    host = (parsed.hostname or "").lower().strip("[]")
    if not host:
        return False
    return host not in _LOOPBACK_HOSTS


def validate_endpoint_url(
    url: str,
    *,
    allow_loopback: bool = False,
    allowed_endpoints: Iterable[str] | None = None,
) -> str:
    """Validate an LLM endpoint URL against SSRF rules and an explicit allowlist."""
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise NormalizedLLMError(
            "Endpoint URL must not be empty.", code="ssrf_blocked"
        )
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


def is_provider_external_effective(provider: Any) -> bool:
    """Return True if a provider is cloud-based OR points at a non-loopback URL."""
    if provider is None:
        return False
    if getattr(provider, "is_external", False):
        return True
    base_url = getattr(provider, "base_url", None)
    return is_external_endpoint(base_url)


def is_provider_call_allowed(
    provider: Any,
    *,
    allow_external: bool = False,
) -> tuple[bool, str | None]:
    """Unified external-generation consent gate across all agentic paths.

    Also catches formally local providers (ollama, lm_studio) whose base_url
    targets a non-loopback external endpoint.
    """
    if provider is None:
        return False, "LLM provider is disabled."
    if getattr(provider, "name", "") == "disabled":
        return False, "LLM provider is disabled."
    if is_provider_external_effective(provider) and not allow_external:
        return (
            False,
            "External LLM provider blocked: explicit user consent "
            "(allow_external=true) is required before sending sanitized context.",
        )
    return True, None


def estimate_prompt_tokens(prompt: str, payload: Any) -> int:
    """Conservative heuristic estimate of input tokens (~4 chars/token)."""
    try:
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        serialized = str(payload)
    total_chars = len(prompt or "") + len(serialized)
    return max(1, (total_chars + 3) // 4)


class BudgetLimitTracker:
    """Pre-flight cumulative token and cost limiter for multi-step research."""

    def __init__(
        self,
        *,
        max_tokens_per_request: int | None = None,
        max_cost_usd_per_request: float | None = None,
        custom_pricing: dict[str, dict[str, float]] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.max_tokens_per_request = max_tokens_per_request
        self.max_cost_usd_per_request = max_cost_usd_per_request
        self.custom_pricing = custom_pricing or {}
        self.total_tokens = 0
        self.total_cost_usd = 0.0
        self.llm_calls = 0

    def check_before_call(
        self,
        *,
        provider: Any,
        prompt: str,
        payload: Any,
        max_output_tokens: int | None = None,
    ) -> None:
        """Enforce token and cost limits BEFORE sending a paid/external request.

        If ``max_cost_usd_per_request`` is configured and the model has no known
        tariff, fails closed with ``NormalizedLLMError(code="limit_exceeded")``.
        """
        est_in = estimate_prompt_tokens(prompt, payload)
        with self._lock:
            if self.max_tokens_per_request is not None:
                projected = self.total_tokens + est_in
                if projected > self.max_tokens_per_request:
                    raise NormalizedLLMError(
                        f"Token limit exceeded before call ({projected} > "
                        f"{self.max_tokens_per_request}).",
                        code="limit_exceeded",
                    )

            if (
                self.max_cost_usd_per_request is not None
                and is_provider_external_effective(provider)
            ):
                p_name = str(getattr(provider, "name", ""))
                p_model = str(getattr(provider, "model", ""))
                tariff = self.custom_pricing.get(
                    f"{p_name}:{p_model}"
                ) or self.custom_pricing.get(p_model)
                if (
                    not isinstance(tariff, dict)
                    or "input_per_1m" not in tariff
                    or "output_per_1m" not in tariff
                ):
                    raise NormalizedLLMError(
                        "Cost limit is configured, but pricing for "
                        f"'{p_name}:{p_model}' is unknown (fail-closed).",
                        code="limit_exceeded",
                    )
                est_out = int(max_output_tokens or 512)
                est_call_cost = (est_in / 1_000_000.0) * float(
                    tariff["input_per_1m"]
                ) + (est_out / 1_000_000.0) * float(tariff["output_per_1m"])
                projected_cost = self.total_cost_usd + est_call_cost
                if projected_cost > self.max_cost_usd_per_request:
                    raise NormalizedLLMError(
                        f"Cost limit exceeded before call (${projected_cost:.6f} > "
                        f"${self.max_cost_usd_per_request:.6f}).",
                        code="limit_exceeded",
                    )

    def record(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        estimated_cost_usd: float | None,
        cost_known: bool,
    ) -> None:
        with self._lock:
            self.llm_calls += 1
            self.total_tokens += max(0, input_tokens) + max(0, output_tokens)
            if cost_known and estimated_cost_usd is not None:
                self.total_cost_usd += float(estimated_cost_usd)


def build_and_emit_usage(
    provider: Any,
    response: Any | None,
    *,
    started_at: float,
    usage_sink: Any = None,
    limit_tracker: BudgetLimitTracker | None = None,
    synthesis_mode: str = "llm_call",
    verified: bool | None = None,
    fallback_reason: str | None = None,
    llm_calls: int = 1,
) -> Any:
    """Build a UsageRecord without inventing 0.0 for unknown external costs."""
    import time

    from aae.llm.models import UsageRecord

    latency_ms = max(0.0, (time.perf_counter() - started_at) * 1000.0)
    effective_ext = is_provider_external_effective(provider)
    if response is None:
        in_tok = 0
        out_tok = 0
        usage_known = False
        cost_known = not effective_ext
        est_cost = 0.0 if not effective_ext else None
        ttft_ms = None
    else:
        in_tok = int(getattr(response, "input_tokens", 0) or 0)
        out_tok = int(getattr(response, "output_tokens", 0) or 0)
        usage_known = bool(getattr(response, "usage_known", False)) or (
            in_tok > 0 or out_tok > 0
        )
        raw_cost = getattr(response, "estimated_cost_usd", None)
        cost_known = bool(getattr(response, "cost_known", False)) or (
            raw_cost is not None and raw_cost > 0
        )
        if not effective_ext and raw_cost == 0.0:
            cost_known = True
        est_cost = raw_cost if cost_known else (0.0 if not effective_ext else None)
        ttft_ms = getattr(response, "ttft_ms", None)

    record = UsageRecord(
        provider=str(getattr(provider, "name", "unknown")),
        model=str(getattr(provider, "model", "")),
        latency_ms=latency_ms,
        input_tokens=in_tok,
        output_tokens=out_tok,
        estimated_cost_usd=est_cost,
        total_tokens=in_tok + out_tok,
        ttft_ms=ttft_ms,
        llm_calls=llm_calls,
        fallback_reason=redact_secrets(fallback_reason) if fallback_reason else None,
        synthesis_mode=synthesis_mode,
        verified=verified,
        cost_known=cost_known,
        usage_known=usage_known,
    )
    if limit_tracker is not None and response is not None:
        limit_tracker.record(
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=est_cost,
            cost_known=cost_known,
        )
    if usage_sink is not None:
        try:
            usage_sink(record)
        except Exception:
            pass
    return record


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
