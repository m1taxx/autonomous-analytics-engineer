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


def test_external_payload_sanitization_strips_raw_rows_and_samples() -> None:
    from aae.llm.security import sanitize_external_llm_payload

    dirty = {
        "source_name": "customers.csv",
        "row_count": 500,
        "anomalies": [
            {
                "column": "email_score",
                "iqr_outlier_count": 3,
                "sample_values": ["alice@corp.local", "secret-val"],
            }
        ],
        "workspace_results": {
            "sql_query": {
                "sql": "SELECT count(*) FROM dataset",
                "row_count": 1,
                "rows": [{"email": "alice@corp.local", "ssn": "123-45-6789"}],
                "sample_rows": [{"name": "Alice"}],
            }
        },
        "file_path": "/secret/path/customers.csv",
        "api_key": "sk-top-secret-key-99999",
        "note": "Authorization: Bearer sk-inline-bearer-token-12345",
    }
    clean = sanitize_external_llm_payload(dirty)
    assert clean["source_name"] == "customers.csv"
    assert clean["row_count"] == 500
    assert clean["anomalies"][0]["iqr_outlier_count"] == 3
    assert "sample_values" not in clean["anomalies"][0]
    sql_block = clean["workspace_results"]["sql_query"]
    assert sql_block["row_count"] == 1
    assert "rows" not in sql_block
    assert "sample_rows" not in sql_block
    assert "file_path" not in clean
    assert "api_key" not in clean
    assert "sk-inline-bearer-token-12345" not in clean["note"]


def test_ollama_ssrf_and_remote_endpoint_consent_bypass_blocked() -> None:
    from aae.llm.ollama import DEFAULT_OLLAMA_URL, OllamaProvider
    from aae.llm.security import (
        is_provider_call_allowed,
        is_provider_external_effective,
    )

    blocked_host = sorted(_BLOCKED_HOSTS)[0]
    with pytest.raises(NormalizedLLMError) as exc_info:
        OllamaProvider(base_url=f"http://{blocked_host}:11434", model="qwen2.5:7b")
    assert exc_info.value.code == "ssrf_blocked"

    remote_ollama = OllamaProvider(
        base_url=DEFAULT_OPENAI_BASE_URL, model="qwen2.5:7b"
    )
    assert remote_ollama.is_external is False
    assert is_provider_external_effective(remote_ollama) is True
    allowed, reason = is_provider_call_allowed(remote_ollama, allow_external=False)
    assert allowed is False
    assert "consent" in (reason or "").lower()

    local_ollama = OllamaProvider(
        base_url=DEFAULT_OLLAMA_URL, model="qwen2.5:7b"
    )
    assert is_provider_external_effective(local_ollama) is False
    req = LLMRequest(task_type="synthesis", prompt="Hi", payload={}, timeout_s=2.0)

    with patch("aae.llm.ollama.safe_urlopen") as mock_open:
        mock_resp = io.BytesIO(
            json.dumps({"response": "Local ok.", "eval_count": 4}).encode("utf-8")
        )
        mock_open.return_value.__enter__.return_value = mock_resp
        resp = local_ollama.generate(req)
    assert resp.text == "Local ok."
    assert mock_open.call_count == 1

    with patch("aae.llm.ollama.safe_urlopen") as mock_stream:
        stream_body = (
            json.dumps({"response": "Hi ", "done": False})
            + "\n"
            + json.dumps({"response": "there", "done": True, "eval_count": 2})
            + "\n"
        ).encode("utf-8")
        mock_stream.return_value.__enter__.return_value = io.BytesIO(stream_body)
        s_resp = local_ollama.generate_stream(req)
    assert s_resp.text == "Hi there"
    assert mock_stream.call_count == 1


def test_preflight_budget_and_fail_closed_cost_limits() -> None:
    from aae.llm.security import BudgetLimitTracker

    ext = create_provider("openai", model="unknown-paid-model", api_key="sk-test-123")
    cost_tracker = BudgetLimitTracker(max_cost_usd_per_request=0.50)
    with pytest.raises(NormalizedLLMError) as exc_info:
        cost_tracker.check_before_call(
            provider=ext,
            prompt="Analyze dataset",
            payload={"rows": 10},
            max_output_tokens=200,
        )
    assert exc_info.value.code == "limit_exceeded"
    assert "fail-closed" in str(exc_info.value).lower()

    tok_tracker = BudgetLimitTracker(max_tokens_per_request=50)
    tok_tracker.record(
        input_tokens=45, output_tokens=0, estimated_cost_usd=None, cost_known=False
    )
    with pytest.raises(NormalizedLLMError) as tok_exc:
        tok_tracker.check_before_call(
            provider=ext,
            prompt="A" * 100,
            payload={},
        )
    assert tok_exc.value.code == "limit_exceeded"

    calls = 0

    class _CountingExt:
        name = "openai"
        model = "unknown-paid-model"
        is_external = True

        def generate(self, _req):
            nonlocal calls
            calls += 1
            raise AssertionError("Provider must not be called when limit fails closed")

    gw = LLMGateway(_CountingExt(), max_cost_usd_per_request=0.10)
    res = gw.generate_summary(
        {"source_name": "a.csv", "rows": 10, "columns": 1}, allow_external=True
    )
    assert calls == 0
    assert res.used_fallback is True
    assert "limit" in (res.fallback_reason or "").lower()


def test_deep_research_allow_external_propagation_and_usage_tracking() -> None:
    from aae.agent.research_runner import run_research_loop
    from aae.llm.models import LLMResponse

    seen_payloads: list[dict] = []
    usage_records: list = []

    class _MockExtResearch:
        name = "openai"
        model = "gpt-4o-mini"
        is_external = True

        def __init__(self) -> None:
            self.calls = 0

        def generate(self, req: LLMRequest) -> LLMResponse:
            self.calls += 1
            seen_payloads.append(req.payload)
            if self.calls == 1:
                text = json.dumps({"action": "call_tool", "tool": "anomalies"})
            else:
                text = json.dumps({"action": "finish", "reason": "done"})
            return LLMResponse(
                text=text,
                input_tokens=40,
                output_tokens=15,
                usage_known=True,
                cost_known=False,
                estimated_cost_usd=None,
            )

    tbl = AnalyticsTable(
        columns=("user_id", "amount"),
        rows=tuple({"user_id": i, "amount": float(i * 10)} for i in range(1, 20)),
        source_name="orders.csv",
    )
    blocked_provider = _MockExtResearch()
    blocked_res = run_research_loop(
        tbl,
        "Find anomalies",
        provider=blocked_provider,
        allow_external=False,
    )
    assert blocked_res.used_fallback is True
    assert blocked_provider.calls == 0

    allowed_provider = _MockExtResearch()
    ok_res = run_research_loop(
        tbl,
        "Find anomalies",
        provider=allowed_provider,
        allow_external=True,
        usage_sink=usage_records.append,
    )
    assert ok_res.plan_mode == "llm_research"
    assert allowed_provider.calls == 2
    assert len(usage_records) == 2
    assert all(
        r.cost_known is False and r.estimated_cost_usd is None
        for r in usage_records
    )
    for obs in ok_res.observations:
        data = obs.get("data") or {}
        for item in data.get("items") or []:
            assert "sample_values" not in item


def test_fastapi_insights_and_agent_runtime_budgets_with_external_provider() -> None:
    from aae.llm.models import LLMResponse

    calls: list[LLMRequest] = []

    class _MockCloud:
        name = "openai"
        model = "gpt-4o-mini"
        is_external = True

        def generate(self, req: LLMRequest) -> LLMResponse:
            calls.append(req)
            return LLMResponse(
                text="Summary grounded in aggregate facts.",
                input_tokens=20,
                output_tokens=10,
                usage_known=True,
                cost_known=False,
                estimated_cost_usd=None,
            )

    app = create_app(llm_provider_factory=_MockCloud)
    client = TestClient(app)

    csv_bytes = b"id,revenue\n1,10\n2,20\n3,30\n"
    res_blocked = client.post(
        "/api/v1/profile",
        data={"summarize": "true"},
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
    )
    assert res_blocked.status_code == 200
    assert len(calls) == 0

    upd = client.put(
        "/api/v1/llm/settings",
        json={
            "active_provider": "openai",
            "active_model": "gpt-4o-mini",
            "allow_external": True,
            "fast_budget_s": 90,
            "deep_budget_s": 120,
            "timeout_s": 45,
            "max_output_tokens": 300,
        },
    )
    assert upd.status_code == 200

    res_profile = client.post(
        "/api/v1/profile",
        data={"summarize": "true"},
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
    )
    assert res_profile.status_code == 200
    assert len(calls) == 1
    assert res_profile.json()["summary"]["used_fallback"] is False

    res_auto = client.post(
        "/api/v1/autonomous",
        data={"summarize": "true"},
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
    )
    assert res_auto.status_code == 200
    assert len(calls) == 2

    usage = client.get("/api/v1/llm/usage").json()
    assert usage["llm_calls"] >= 2
    assert usage["cost_known"] is False
    assert usage["estimated_cost_usd"] is None
    assert usage["total_tokens"] >= 60


def test_budget_limit_tracker_reserves_input_and_max_output_tokens() -> None:
    from aae.llm.security import BudgetLimitTracker, estimate_prompt_tokens

    cyr_est = estimate_prompt_tokens("Проанализируй метрики датасета", {})
    assert cyr_est > len("Проанализируй метрики датасета") // 4

    ext = create_provider("openai", model="gpt-4o-mini", api_key="sk-test-123")
    tracker = BudgetLimitTracker(
        max_tokens_per_request=400,
        max_cost_usd_per_request=1.0,
        custom_pricing={
            "openai:gpt-4o-mini": {"input_per_1m": 1.0, "output_per_1m": 2.0}
        },
    )

    reserved_tok, reserved_cost = tracker.check_before_call(
        provider=ext,
        prompt="Short prompt",
        payload={"rows": 10},
        max_output_tokens=200,
    )
    assert reserved_tok > 200
    assert tracker.reserved_tokens == reserved_tok
    assert tracker.reserved_cost_usd == pytest.approx(reserved_cost)

    # A second call while the first reservation is pending must be blocked.
    with pytest.raises(NormalizedLLMError) as exc_info:
        tracker.check_before_call(
            provider=ext,
            prompt="Second prompt",
            payload={"rows": 10},
            max_output_tokens=200,
        )
    msg = str(exc_info.value).lower()
    assert exc_info.value.code == "limit_exceeded"
    assert "max output reserved" in msg
    assert "not an exact tokenizer guarantee" in msg

    # Recording actual usage settles the pending reservation cleanly.
    tracker.record(
        input_tokens=15,
        output_tokens=25,
        estimated_cost_usd=0.000065,
        cost_known=True,
    )
    assert tracker.reserved_tokens == 0
    assert tracker.reserved_cost_usd == pytest.approx(0.0)
    assert tracker.total_tokens == 40
    assert tracker.llm_calls == 1
