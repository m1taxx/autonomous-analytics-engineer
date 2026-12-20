"""Unit & integration tests for the Multi-Provider AI Gateway (PR #43)."""

from __future__ import annotations

import io
import json
import threading
import urllib.error
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from aae.agent.evidence import EvidenceStore, populate_evidence_from_payload
from aae.agent.models import ToolExecutionRecord
from aae.agent.planner import plan_with_llm
from aae.agent.research import decide_next_research_step
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.synthesis import synthesize_research_answer
from aae.agent.text_to_sql import run_text_to_sql
from aae.analytics import AnalyticsTable
from aae.api.app import create_app
from aae.llm import (
    AnthropicProvider,
    GatewaySettings,
    GeminiProvider,
    LLMGateway,
    LLMRequest,
    NormalizedLLMError,
    OllamaProvider,
    OpenAICompatibleProvider,
    SettingsStore,
    create_provider,
    estimate_cost_usd,
    is_provider_call_allowed,
    list_provider_specs,
    redact_secrets,
    validate_endpoint_url,
)
from aae.llm.config import (
    DEFAULT_LM_STUDIO_URL,
    DEFAULT_OPENAI_BASE_URL,
    DEFAULT_OPENROUTER_BASE_URL,
)
from aae.llm.security import _BLOCKED_HOSTS


class _FakeHTTPResponse:
    def __init__(self, payload: bytes | list[bytes]) -> None:
        if isinstance(payload, list):
            self._lines = payload
            self._raw = b"".join(payload)
        else:
            self._raw = payload
            self._lines = [payload]

    def read(self, _n: int = -1) -> bytes:
        return self._raw

    def __iter__(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_registry_lists_all_seven_providers_and_factory_creates_adapters() -> None:
    ids = [spec.id for spec in list_provider_specs()]
    assert ids == [
        "ollama",
        "lm_studio",
        "openai",
        "anthropic",
        "gemini",
        "openrouter",
        "custom_openai",
    ]
    assert isinstance(create_provider("ollama", model="qwen2.5:7b"), OllamaProvider)
    assert isinstance(
        create_provider("lm_studio", model="local-model"), OpenAICompatibleProvider
    )
    assert isinstance(
        create_provider("openai", model="gpt-4o-mini", api_key="sk-test"),
        OpenAICompatibleProvider,
    )
    assert isinstance(
        create_provider("openrouter", model="openai/gpt-4o-mini", api_key="sk-test"),
        OpenAICompatibleProvider,
    )
    assert isinstance(
        create_provider(
            "custom_openai",
            model="my-model",
            base_url=DEFAULT_OPENROUTER_BASE_URL,
            allowed_endpoints=[DEFAULT_OPENROUTER_BASE_URL],
        ),
        OpenAICompatibleProvider,
    )
    assert isinstance(
        create_provider("anthropic", model="claude-3-5-sonnet", api_key="sk-ant"),
        AnthropicProvider,
    )
    assert isinstance(
        create_provider("gemini", model="gemini-2.5-flash", api_key="AIzaTestKey"),
        GeminiProvider,
    )


def test_ssrf_protection_blocks_metadata_schemes_and_disallowed_origins() -> None:
    for blocked_host in sorted(_BLOCKED_HOSTS):
        with pytest.raises(NormalizedLLMError) as exc_info:
            validate_endpoint_url(f"http://{blocked_host}/probe", allow_loopback=False)
        assert exc_info.value.code == "ssrf_blocked"

    for bad_scheme in ("file", "ftp", "gopher"):
        with pytest.raises(NormalizedLLMError) as exc_info:
            validate_endpoint_url(
                f"{bad_scheme}://invalid-host/v1", allow_loopback=False
            )
        assert exc_info.value.code == "ssrf_blocked"

    with pytest.raises(NormalizedLLMError) as exc_info:
        validate_endpoint_url(
            DEFAULT_OPENROUTER_BASE_URL,
            allow_loopback=False,
            allowed_endpoints=[DEFAULT_OPENAI_BASE_URL],
        )
    assert exc_info.value.code == "ssrf_blocked"

    assert (
        validate_endpoint_url(DEFAULT_LM_STUDIO_URL, allow_loopback=True)
        == DEFAULT_LM_STUDIO_URL
    )


def test_openai_compatible_generate_stream_and_no_ollama_params() -> None:
    provider = OpenAICompatibleProvider(
        provider_id="openai",
        model="gpt-4o-mini",
        base_url=DEFAULT_OPENAI_BASE_URL,
        api_key="sk-secret-1234567890",
        is_external=True,
    )
    captured_body: dict[str, Any] = {}

    def _fake_open(req, timeout=0):
        nonlocal captured_body
        captured_body = json.loads(req.data.decode("utf-8"))
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "choices": [{"message": {"content": "Verified answer."}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                }
            ).encode("utf-8")
        )

    req = LLMRequest(
        task_type="synthesis",
        prompt="Summarize",
        payload={"rows": 100},
        timeout_s=10.0,
        num_ctx=4096,
        keep_alive="10m",
        num_predict=256,
    )
    with patch("aae.llm.adapters.safe_urlopen", side_effect=_fake_open):
        resp = provider.generate(req)

    assert resp.text == "Verified answer."
    assert resp.input_tokens == 120
    assert resp.output_tokens == 30
    assert resp.usage_known is True
    assert resp.cost_known is False
    assert resp.estimated_cost_usd is None
    assert "num_ctx" not in captured_body
    assert "keep_alive" not in captured_body
    assert "num_predict" not in captured_body
    assert captured_body["max_tokens"] == 256

    sse_lines = [
        b": OPENROUTER PROCESSING\n",
        b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n',
        b'data: {"choices":[{"delta":{"content":"world"}}]}\n',
        (
            b'data: {"choices":[],"usage":'
            b'{"prompt_tokens":50,"completion_tokens":10,"cost":0.0005}}\n'
        ),
        b"data: [DONE]\n",
    ]
    tokens: list[str] = []
    with patch(
        "aae.llm.adapters.safe_urlopen", return_value=_FakeHTTPResponse(sse_lines)
    ):
        stream_resp = provider.generate_stream(req, on_token=tokens.append)
    assert stream_resp.text == "Hello world"
    assert tokens == ["Hello ", "world"]
    assert stream_resp.cost_known is True
    assert stream_resp.estimated_cost_usd == pytest.approx(0.0005)

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(NormalizedLLMError) as exc_info:
        provider.generate_stream(req, cancel_event=cancel)
    assert exc_info.value.code == "cancelled"


def test_anthropic_and_gemini_adapters_use_header_auth_and_parse_usage() -> None:
    anthropic = AnthropicProvider(
        model="claude-3-5-sonnet-latest", api_key="sk-ant-api03-secret"
    )
    anth_headers: dict[str, str] = {}

    def _fake_anth(req, timeout=0):
        nonlocal anth_headers
        anth_headers = dict(req.header_items())
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "content": [{"type": "text", "text": "Claude response."}],
                    "usage": {"input_tokens": 80, "output_tokens": 20},
                }
            ).encode("utf-8")
        )

    req = LLMRequest(task_type="synthesis", prompt="Hi", payload={}, timeout_s=10.0)
    with patch("aae.llm.adapters.safe_urlopen", side_effect=_fake_anth):
        a_resp = anthropic.generate(req)
    assert a_resp.text == "Claude response."
    assert a_resp.input_tokens == 80
    assert a_resp.output_tokens == 20
    assert anth_headers.get("X-api-key") == "sk-ant-api03-secret"
    assert anth_headers.get("Anthropic-version") == "2023-06-01"

    gemini = GeminiProvider(model="gemini-2.5-flash", api_key="AIzaSySecretKey12345")
    gem_url = ""
    gem_headers: dict[str, str] = {}

    def _fake_gem(req, timeout=0):
        nonlocal gem_url, gem_headers
        gem_url = req.full_url
        gem_headers = dict(req.header_items())
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "candidates": [
                        {"content": {"parts": [{"text": "Gemini response."}]}}
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 90,
                        "candidatesTokenCount": 25,
                    },
                }
            ).encode("utf-8")
        )

    with patch("aae.llm.adapters.safe_urlopen", side_effect=_fake_gem):
        g_resp = gemini.generate(req)
    assert g_resp.text == "Gemini response."
    assert g_resp.input_tokens == 90
    assert g_resp.output_tokens == 25
    assert "AIzaSySecretKey12345" not in gem_url
    assert gem_headers.get("X-goog-api-key") == "AIzaSySecretKey12345"


def test_error_normalization_and_secret_redaction() -> None:
    secret = "sk-super-secret-value-9999"
    provider = OpenAICompatibleProvider(
        provider_id="openai",
        model="gpt-4o-mini",
        base_url=DEFAULT_OPENAI_BASE_URL,
        api_key=secret,
        is_external=True,
    )
    req = LLMRequest(task_type="synthesis", prompt="Test", payload={}, timeout_s=5.0)
    err_url = f"{DEFAULT_OPENAI_BASE_URL}/chat/completions"

    def _err_401(_req, timeout=0):
        raise urllib.error.HTTPError(
            err_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(f"Invalid key {secret}".encode()),
        )

    with patch("aae.llm.adapters.safe_urlopen", side_effect=_err_401):
        with pytest.raises(NormalizedLLMError) as exc_info:
            provider.generate(req)
    assert exc_info.value.code == "auth_error"
    assert secret not in str(exc_info.value)

    def _err_429(_req, timeout=0):
        raise urllib.error.HTTPError(
            err_url,
            429,
            "Too Many Requests",
            {},
            io.BytesIO(b"Rate limit exceeded"),
        )

    with patch("aae.llm.adapters.safe_urlopen", side_effect=_err_429):
        with pytest.raises(NormalizedLLMError) as exc_info:
            provider.generate(req)
    assert exc_info.value.code == "rate_limit"
    assert exc_info.value.retryable is True

    assert "[REDACTED]" in redact_secrets(f"Authorization: Bearer {secret}")


def test_external_consent_policy_and_evidence_validator_across_providers() -> None:
    ext = create_provider("openai", model="gpt-4o-mini", api_key="sk-test-123456")
    assert is_provider_call_allowed(ext, allow_external=False)[0] is False
    assert is_provider_call_allowed(ext, allow_external=True)[0] is True

    ok_plan, reason = plan_with_llm(
        ext, message="Summary", columns=["a"], history=[], allow_external=False
    )
    assert ok_plan is None and "consent" in (reason or "").lower()

    ok_step, reason = decide_next_research_step(
        ext,
        message="Analyze",
        schema={},
        observations=[],
        history=[],
        allow_external=False,
    )
    assert ok_step is None and "consent" in (reason or "").lower()

    tbl = AnalyticsTable(columns=("x",), rows=({"x": 1},))
    sql_res = run_text_to_sql(
        ext, question="Count rows", tables={"t": tbl}, allow_external=False
    )
    assert sql_res.ok is False and "consent" in sql_res.errors[0].lower()

    gw = LLMGateway(ext)
    summary = gw.generate_summary(
        {"source_name": "a.csv", "rows": 10, "columns": 1}, allow_external=False
    )
    assert summary.used_fallback is True
    assert "allow_external" in (summary.fallback_reason or "")
    assert summary.usage.cost_known is False
    assert summary.usage.estimated_cost_usd is None

    store = EvidenceStore()
    payload = {
        "source_name": "orders.csv",
        "rows": 250,
        "columns": 2,
        "duplicate_rows": 0,
        "numeric_columns": ["revenue"],
        "categorical_columns": [],
        "binary_columns": [],
        "workspace_results": {},
    }
    populate_evidence_from_payload(store, payload, ["profile"])
    loop_res = ResearchLoopResult(
        plan_mode="fast_deterministic",
        iterations=1,
        executed_tools=["profile"],
        tool_records=[ToolExecutionRecord(tool="profile", status="ok", summary="ok")],
        observations=[],
        ctx=payload,
    )

    class _FakeExt:
        name = "openai"
        model = "gpt-4o-mini"
        is_external = True

        def generate(self, _req):
            from aae.llm.models import LLMResponse

            return LLMResponse(
                text="Dataset has [[ev_rows]] rows. Revenue surged 999.9%.",
                input_tokens=10,
                output_tokens=10,
                usage_known=True,
                cost_known=False,
            )

    blocked = synthesize_research_answer(
        _FakeExt(),
        question="Summarize",
        result=loop_res,
        store=store,
        payload=payload,
        allow_external=False,
        max_repair_attempts=0,
    )
    assert blocked.used_fallback is True
    assert blocked.fallback_reason == "consent_required"

    allowed = synthesize_research_answer(
        _FakeExt(),
        question="Summarize",
        result=loop_res,
        store=store,
        payload=payload,
        allow_external=True,
        max_repair_attempts=0,
    )
    assert allowed.verified is False
    assert allowed.fallback_reason == "unsupported_number"
    assert "250" in allowed.text
    assert "999.9%" not in allowed.text


def test_honest_cost_estimation_and_settings_store_never_writes_keys(tmp_path) -> None:
    cost, known = estimate_cost_usd(
        provider="openai",
        model="unknown-model",
        input_tokens=100,
        output_tokens=50,
        usage_known=True,
    )
    assert cost is None and known is False

    cost_local, known_local = estimate_cost_usd(
        provider="ollama",
        model="qwen2.5:7b",
        input_tokens=100,
        output_tokens=50,
        usage_known=True,
    )
    assert cost_local == 0.0 and known_local is True

    store = SettingsStore(GatewaySettings.from_env(), config_dir=tmp_path)
    store.update(
        {
            "active_provider": "openai",
            "active_model": "gpt-4o-mini",
            "api_key": "sk-never-write-to-disk-12345",
            "allow_external": True,
        }
    )
    disk_text = (tmp_path / "llm_settings.json").read_text(encoding="utf-8")
    assert "sk-never-write-to-disk-12345" not in disk_text
    assert store.is_api_key_configured("openai") is True


def test_fastapi_llm_endpoints_switch_provider_without_leaking_keys() -> None:
    app = create_app()
    client = TestClient(app)

    prov_res = client.get("/api/v1/llm/providers")
    assert prov_res.status_code == 200
    prov_ids = [p["id"] for p in prov_res.json()["providers"]]
    assert "openai" in prov_ids and "anthropic" in prov_ids and "gemini" in prov_ids

    upd_res = client.put(
        "/api/v1/llm/settings",
        json={
            "active_provider": "openai",
            "active_model": "gpt-4o-mini",
            "api_key": "sk-secret-api-test-key-xyz",
            "allow_external": False,
        },
    )
    assert upd_res.status_code == 200
    body_text = upd_res.text
    assert "sk-secret-api-test-key-xyz" not in body_text
    assert upd_res.json()["api_key_configured"]["openai"] is True

    blocked_host = sorted(_BLOCKED_HOSTS)[0]
    ssrf_res = client.put(
        "/api/v1/llm/settings",
        json={
            "provider_id": "custom_openai",
            "endpoint": f"http://{blocked_host}/probe",
        },
    )
    assert ssrf_res.status_code == 400

    usage_res = client.get("/api/v1/llm/usage")
    assert usage_res.status_code == 200
    assert usage_res.json()["cost_known"] is False
    assert usage_res.json()["estimated_cost_usd"] is None
