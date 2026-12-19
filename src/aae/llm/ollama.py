"""Local Ollama HTTP adapter implementing the LLMProvider protocol."""

import json
import urllib.error
import urllib.request
from typing import Any

from aae.llm.models import LLMRequest, LLMResponse

DEFAULT_OLLAMA_HOST = "127.0.0.1"
DEFAULT_OLLAMA_PORT = 11434
DEFAULT_OLLAMA_URL = f"http://{DEFAULT_OLLAMA_HOST}:{DEFAULT_OLLAMA_PORT}"
DEFAULT_OLLAMA_MODEL = "qwen2.5"


def _parse_token_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


class OllamaProvider:
    """Local Ollama provider using only Python's standard library."""

    name = "ollama"
    is_external = False

    def __init__(
        self,
        *,
        model: str = DEFAULT_OLLAMA_MODEL,
        base_url: str = DEFAULT_OLLAMA_URL,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")

    def _build_prompt(self, request: LLMRequest) -> str:
        payload_json = json.dumps(request.payload, ensure_ascii=False, indent=2)
        return f"{request.prompt}\n\nReport JSON:\n{payload_json}"

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send a sanitized request to the local Ollama /api/generate endpoint."""
        endpoint = f"{self.base_url}/api/generate"
        body = json.dumps(
            {
                "model": self.model,
                "prompt": self._build_prompt(request),
                "stream": False,
            }
        ).encode("utf-8")

        http_request = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                http_request, timeout=request.timeout_s
            ) as resp:
                raw_bytes = resp.read()
        except TimeoutError as exc:
            raise TimeoutError(f"Ollama request timed out: {exc}") from exc
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Ollama returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TimeoutError(
                    f"Ollama request timed out: {exc.reason}"
                ) from exc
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

        return LLMResponse(
            text=text.strip(),
            input_tokens=_parse_token_count(data.get("prompt_eval_count")),
            output_tokens=_parse_token_count(data.get("eval_count")),
            estimated_cost_usd=0.0,
        )
