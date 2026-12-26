"""Unit tests for the local Ollama HTTP provider adapter."""

import json
import urllib.error
from typing import Any
from unittest.mock import patch

import pytest

from aae.llm import LLMGateway, LLMRequest, OllamaProvider


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def _sample_report() -> dict[str, Any]:
    return {
        "info": {"rows": 10, "columns": 2, "source_name": "orders.csv"},
        "columns": [],
        "duplicate_rows": 0,
        "issues": [
            {
                "code": "outliers_detected",
                "severity": "warning",
                "message": "Found 1 outlier.",
                "column": "amount",
            }
        ],
    }


def test_ollama_provider_success_parses_response_and_tokens() -> None:
    payload = json.dumps(
        {
            "response": "  Dataset looks clean except 1 outlier in amount.  ",
            "prompt_eval_count": 85,
            "eval_count": 19,
        }
    ).encode("utf-8")
    provider = OllamaProvider(model="qwen2.5")
    request = LLMRequest(
        task_type="profile_summary",
        prompt="Summarize.",
        payload=_sample_report(),
        timeout_s=10.0,
    )

    with patch("aae.llm.ollama.safe_urlopen", return_value=_FakeHTTPResponse(payload)):
        response = provider.generate(request)

    assert provider.is_external is False
    assert response.text == "Dataset looks clean except 1 outlier in amount."
    assert response.input_tokens == 85
    assert response.output_tokens == 19
    assert response.estimated_cost_usd == 0.0


def test_ollama_unreachable_triggers_deterministic_fallback() -> None:
    provider = OllamaProvider(model="qwen2.5")
    gateway = LLMGateway(provider)

    with patch(
        "aae.llm.ollama.safe_urlopen",
        side_effect=urllib.error.URLError("connection refused"),
    ):
        result = gateway.generate_summary(_sample_report())

    assert result.used_fallback is True
    assert result.fallback_reason is not None
    assert "unreachable" in result.fallback_reason.lower()
    assert "orders.csv" in result.summary
    assert result.usage.provider == "ollama"


def test_ollama_timeout_triggers_deterministic_fallback() -> None:
    provider = OllamaProvider(model="qwen2.5")
    gateway = LLMGateway(provider)

    with patch("aae.llm.ollama.safe_urlopen", side_effect=TimeoutError("timed out")):
        result = gateway.generate_summary(_sample_report(), timeout_s=0.5)

    assert result.used_fallback is True
    assert result.fallback_reason is not None
    assert "TimeoutError" in result.fallback_reason
    assert "10 rows" in result.summary


@pytest.mark.parametrize(
    "raw_body",
    [
        b"not json at all",
        b'{"response": ""}',
        b'{"response": "   "}',
        b'{"done": true}',
    ],
)
def test_ollama_malformed_or_empty_response_triggers_fallback(
    raw_body: bytes,
) -> None:
    provider = OllamaProvider(model="qwen2.5")
    gateway = LLMGateway(provider)

    with patch("aae.llm.ollama.safe_urlopen", return_value=_FakeHTTPResponse(raw_body)):
        result = gateway.generate_summary(_sample_report())

    assert result.used_fallback is True
    assert result.fallback_reason is not None
    assert "orders.csv" in result.summary


def test_ollama_sends_structured_schema_only_on_requested_generation() -> None:
    schema = {"type": "object", "properties": {"action": {"type": "string"}}}
    provider = OllamaProvider(model="qwen2.5")
    request = LLMRequest(
        task_type="agent_research_step",
        prompt="Choose action.",
        payload={},
        timeout_s=10.0,
        response_schema=schema,
        temperature=0.0,
    )
    response = _FakeHTTPResponse(b'{"response":"{}"}')
    with patch("aae.llm.ollama.safe_urlopen", return_value=response) as mocked:
        provider.generate(request)
        body = json.loads(mocked.call_args.args[0].data)
    assert body["format"] == schema
    assert body["options"]["temperature"] == 0.0

    plain = LLMRequest("profile_summary", "Summarize", {}, 10.0)
    with patch("aae.llm.ollama.safe_urlopen", return_value=response) as mocked:
        provider.generate(plain)
        body = json.loads(mocked.call_args.args[0].data)
    assert "format" not in body
