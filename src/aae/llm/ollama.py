"""Local Ollama HTTP adapter implementing the LLMProvider protocol."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from aae.llm.models import (
    ConnectionTestResult,
    LLMRequest,
    LLMResponse,
    ModelInfo,
    ProviderCapabilities,
)
from aae.llm.security import safe_urlopen, validate_endpoint_url

DEFAULT_OLLAMA_HOST = "127.0.0.1"
DEFAULT_OLLAMA_PORT = 11434
DEFAULT_OLLAMA_URL = f"http://{DEFAULT_OLLAMA_HOST}:{DEFAULT_OLLAMA_PORT}"
DEFAULT_OLLAMA_MODEL = "qwen2.5"
DEFAULT_KEEP_ALIVE = "10m"


def _parse_token_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


def _is_cancelled(cancel_event: Any) -> bool:
    return cancel_event is not None and bool(
        getattr(cancel_event, "is_set", lambda: False)()
    )


class OllamaCancelledError(RuntimeError):
    """Raised when an in-flight Ollama request is cancelled by the caller."""


class OllamaProvider:
    """Local Ollama provider using only Python's standard library."""

    name = "ollama"
    is_external = False

    def __init__(
        self,
        *,
        model: str = DEFAULT_OLLAMA_MODEL,
        base_url: str = DEFAULT_OLLAMA_URL,
        keep_alive: str = DEFAULT_KEEP_ALIVE,
        allowed_endpoints: list[str] | None = None,
    ) -> None:
        self.model = model
        self.base_url = validate_endpoint_url(
            base_url,
            allow_loopback=True,
            allowed_endpoints=allowed_endpoints,
        )
        self.keep_alive = keep_alive
        self.capabilities = ProviderCapabilities(
            streaming=True,
            model_listing=True,
            tool_calling=False,
            json_mode=True,
            is_local=True,
            requires_api_key=False,
            supports_custom_endpoint=True,
        )

    def list_models(self, *, timeout_s: float = 3.0) -> list[ModelInfo]:
        """List locally pulled models via Ollama /api/tags."""
        req = urllib.request.Request(
            f"{self.base_url}/api/tags", method="GET"
        )
        with safe_urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read(1_048_576).decode("utf-8"))
        models: list[ModelInfo] = []
        for item in payload.get("models", []):
            if isinstance(item, dict) and item.get("name"):
                name = str(item["name"])
                models.append(ModelInfo(id=name, name=name))
        return models

    def test_connection(self, *, timeout_s: float = 3.0) -> ConnectionTestResult:
        """Probe Ollama /api/tags and verify the configured model is available."""
        started = time.perf_counter()
        try:
            models = self.list_models(timeout_s=timeout_s)
            ids = [m.id for m in models]
            available = self.model in ids or (
                ":" not in self.model and f"{self.model}:latest" in ids
            )
            latency_ms = (time.perf_counter() - started) * 1000.0
            return ConnectionTestResult(
                ok=True,
                provider=self.name,
                model=self.model,
                status="ready" if available else "model_missing",
                latency_ms=latency_ms,
                models=ids[:100],
                message=(
                    f"Ollama ready with model '{self.model}'."
                    if available
                    else f"Ollama reachable, but model '{self.model}' is missing."
                ),
            )
        except (OSError, ValueError, TypeError) as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            return ConnectionTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                status="unreachable",
                latency_ms=latency_ms,
                error_code="unreachable",
                message=f"Ollama is unreachable: {exc}",
            )

    def _build_prompt(self, request: LLMRequest) -> str:
        # Compact JSON reduces prompt tokens significantly on CPU-only Ollama.
        payload_json = json.dumps(
            request.payload, ensure_ascii=False, separators=(",", ":")
        )
        return f"{request.prompt}\n\nData:\n{payload_json}"

    def _build_body(self, request: LLMRequest, *, stream: bool) -> bytes:
        body: dict[str, Any] = {
            "model": self.model,
            "prompt": self._build_prompt(request),
            "stream": stream,
            "keep_alive": request.keep_alive or self.keep_alive,
        }
        if request.response_schema is not None:
            body["format"] = request.response_schema
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.num_predict is not None and request.num_predict > 0:
            options["num_predict"] = int(request.num_predict)
        if request.num_ctx is not None and request.num_ctx > 0:
            options["num_ctx"] = int(request.num_ctx)
        if options:
            body["options"] = options
        return json.dumps(body, ensure_ascii=False).encode("utf-8")

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send a sanitized request to the local Ollama /api/generate endpoint."""
        if _is_cancelled(request.cancel_event):
            raise OllamaCancelledError("Ollama request cancelled before start.")
        endpoint = f"{self.base_url}/api/generate"
        http_request = urllib.request.Request(
            endpoint,
            data=self._build_body(request, stream=False),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with safe_urlopen(
                http_request, timeout=request.timeout_s
            ) as resp:
                if _is_cancelled(request.cancel_event):
                    raise OllamaCancelledError("Ollama request cancelled.")
                raw_bytes = resp.read()
        except OllamaCancelledError:
            raise
        except TimeoutError as exc:
            raise TimeoutError(f"Ollama request timed out: {exc}") from exc
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Ollama returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError(f"Ollama request timed out: {exc.reason}") from exc
            raise RuntimeError(f"Ollama is unreachable: {exc.reason}") from exc

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Invalid JSON from Ollama: {exc}") from exc

        if not isinstance(data, dict):
            raise RuntimeError("Ollama returned a non-object JSON payload.")

        text = data.get("response")
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("Ollama returned an empty or missing 'response' field.")

        in_tok = _parse_token_count(data.get("prompt_eval_count"))
        out_tok = _parse_token_count(data.get("eval_count"))
        usage_known = "prompt_eval_count" in data or "eval_count" in data
        raw_done = data.get("done_reason")
        finish_reason = (
            str(raw_done).strip()
            if isinstance(raw_done, str) and raw_done.strip()
            else None
        )
        return LLMResponse(
            text=text.strip(),
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=0.0,
            cost_known=True,
            usage_known=usage_known,
            finish_reason=finish_reason,
        )

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        """Stream NDJSON tokens from /api/generate with cooperative cancellation."""
        active_cancel = (
            cancel_event if cancel_event is not None else request.cancel_event
        )
        if _is_cancelled(active_cancel):
            raise OllamaCancelledError("Ollama stream cancelled before start.")

        endpoint = f"{self.base_url}/api/generate"
        http_request = urllib.request.Request(
            endpoint,
            data=self._build_body(request, stream=True),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        chunks: list[str] = []
        input_tokens = 0
        output_tokens = 0
        deadline = time.monotonic() + max(0.1, float(request.timeout_s))

        try:
            with safe_urlopen(
                http_request, timeout=request.timeout_s
            ) as resp:
                for raw_line in resp:
                    if _is_cancelled(active_cancel):
                        raise OllamaCancelledError("Ollama stream cancelled.")
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            "Ollama stream exceeded deadline "
                            f"({request.timeout_s:.1f}s)."
                        )
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise RuntimeError(
                            f"Invalid stream JSON from Ollama: {exc}"
                        ) from exc
                    if not isinstance(chunk, dict):
                        continue
                    delta = chunk.get("response")
                    if isinstance(delta, str) and delta:
                        chunks.append(delta)
                        if on_token is not None:
                            on_token(delta)
                    if chunk.get("done"):
                        input_tokens = _parse_token_count(
                            chunk.get("prompt_eval_count")
                        )
                        output_tokens = _parse_token_count(chunk.get("eval_count"))
                        break
        except OllamaCancelledError:
            raise
        except TimeoutError as exc:
            raise TimeoutError(f"Ollama stream timed out: {exc}") from exc
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Ollama returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError(f"Ollama stream timed out: {exc.reason}") from exc
            raise RuntimeError(f"Ollama is unreachable: {exc.reason}") from exc

        text = "".join(chunks).strip()
        if not text:
            raise RuntimeError("Ollama stream returned an empty response.")

        return LLMResponse(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_cost_usd=0.0,
        )
