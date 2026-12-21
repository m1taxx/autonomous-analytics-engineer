"""Comprehensive tests for PR #41: budget, modes, streaming, cancel & eval."""

from __future__ import annotations

import io
import json
import threading
import time
from typing import Any
from unittest.mock import patch

import pytest

from aae.agent.evidence import EvidenceStore
from aae.agent.live_research import stream_live_research
from aae.agent.memory import AnalysisCache, MemoryScope
from aae.agent.models import AgentLimits, ExecutionBudget, research_mode_limits
from aae.agent.research_runner import run_research_loop
from aae.agent.validator import verify_claims_with_context
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse
from aae.llm.ollama import OllamaCancelledError, OllamaProvider


class _FakeStreamProvider:
    is_external = False
    provider_name = "ollama"
    model = "qwen2.5:7b"

    def __init__(
        self,
        responses: list[str],
        *,
        delay_s: float = 0.0,
        stream_chunks: list[str] | None = None,
    ) -> None:
        self._responses = list(responses)
        self._delay_s = delay_s
        self._stream_chunks = stream_chunks
        self.calls: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self._delay_s:
            time.sleep(self._delay_s)
        text = self._responses.pop(0) if self._responses else '{"action":"finish"}'
        return LLMResponse(text=text, input_tokens=10, output_tokens=10)

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Any = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        self.calls.append(request)
        chunks = self._stream_chunks or [self._responses.pop(0)]
        out: list[str] = []
        for chunk in chunks:
            if cancel_event is not None and cancel_event.is_set():
                raise OllamaCancelledError("Cancelled")
            out.append(chunk)
            if on_token is not None:
                on_token(chunk)
        return LLMResponse(text="".join(out), input_tokens=10, output_tokens=len(out))


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def _domain_table(domain: str) -> AnalyticsTable:
    if domain == "ecommerce":
        return AnalyticsTable(
            columns=("order_id", "category", "revenue"),
            rows=(
                (1, "electronics", 250.0),
                (2, "apparel", 80.0),
                (3, "electronics", 310.0),
            ),
            source_name="orders.csv",
        )
    if domain == "product":
        return AnalyticsTable(
            columns=("user_id", "variant", "retention_1", "retention_7"),
            rows=(
                (1, "control", 1, 0),
                (2, "control", 0, 0),
                (3, "treatment", 1, 1),
                (4, "treatment", 1, 0),
            ),
            source_name="retention.csv",
        )
    if domain == "marketing":
        return AnalyticsTable(
            columns=("campaign", "spend", "conversions"),
            rows=(
                ("search", 100.0, 20.0),
                ("social", 150.0, 15.0),
                ("email", 40.0, 12.0),
            ),
            source_name="campaigns.csv",
        )
    return AnalyticsTable(
        columns=("rep", "region", "deal_size"),
        rows=(
            ("alice", "emea", 12000.0),
            ("bob", "apac", 8000.0),
            ("carol", "emea", 15000.0),
        ),
        source_name="sales.csv",
    )


def test_adaptive_research_mode_limits() -> None:
    fast = research_mode_limits("fast")
    deep = research_mode_limits("deep")
    det = research_mode_limits("deterministic")
    assert fast.max_iterations == 2
    assert fast.max_tool_calls == 2
    assert fast.max_plan_retries == 1
    assert fast.timeout_s == pytest.approx(90.0)
    assert fast.llm_timeout_s == pytest.approx(60.0)
    assert deep.max_iterations == 5
    assert deep.timeout_s == pytest.approx(120.0)
    assert det.max_iterations == 1
    assert det.max_tool_calls == 6


@pytest.mark.parametrize(
    ("requested", "per_call", "expected_total", "expected_call"),
    [
        (300.0, 150.0, 300.0, 150.0),
        (600.0, 120.0, 600.0, 120.0),
        (900.0, 900.0, 600.0, 600.0),
        (60.0, 120.0, 60.0, 60.0),
    ],
)
def test_deep_research_honors_configured_budget(
    requested: float, per_call: float, expected_total: float, expected_call: float
) -> None:
    limits = research_mode_limits(
        "deep", base=AgentLimits(timeout_s=requested, llm_timeout_s=per_call)
    )
    assert limits.timeout_s == expected_total
    assert limits.llm_timeout_s == expected_call


def test_deep_stream_uses_configured_budget_and_per_call_timeout() -> None:
    provider = _FakeStreamProvider(
        responses=[
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish"}',
            "Dataset has 3 rows and 3 columns.",
        ],
        stream_chunks=["Dataset has 3 rows and 3 columns."],
    )
    events = list(
        stream_live_research(
            _domain_table("ecommerce"),
            "Profile orders",
            use_llm=True,
            research_mode="deep",
            limits=AgentLimits(timeout_s=300.0, llm_timeout_s=150.0),
            llm_provider_factory=lambda: provider,
        )
    )
    assert '"timeout_s": 300.0' in "".join(events)
    assert provider.calls[0].timeout_s == pytest.approx(150.0)
    assert "event: done" in "".join(events)


def test_execution_budget_deadline_and_cancel() -> None:
    budget = ExecutionBudget(timeout_s=0.05)
    assert budget.step_timeout(10.0) <= 0.05
    time.sleep(0.07)
    assert budget.is_exhausted() is True
    assert budget.step_timeout(10.0) == 0.0
    budget.cancel()
    assert budget.is_cancelled() is True


def test_ollama_provider_compact_body_keep_alive_and_stream() -> None:
    provider = OllamaProvider(model="qwen2.5:7b", keep_alive="15m")
    req = LLMRequest(
        task_type="agent_research_step",
        prompt="Decide next step",
        payload={"question": "Total revenue", "rows": 3},
        timeout_s=10.0,
        num_predict=128,
        num_ctx=4096,
    )
    body = json.loads(provider._build_body(req, stream=True).decode("utf-8"))
    assert body["stream"] is True
    assert body["keep_alive"] == "15m"
    assert body["options"] == {"num_predict": 128, "num_ctx": 4096}
    assert "\n  " not in body["prompt"]

    ndjson = (
        b'{"response":"Hello ","done":false}\n'
        b'{"response":"world!","done":true,"prompt_eval_count":9,"eval_count":2}\n'
    )
    seen: list[str] = []
    with patch(
        "aae.llm.ollama.safe_urlopen",
        return_value=_FakeHTTPResponse(ndjson),
    ):
        resp = provider.generate_stream(req, on_token=seen.append)
    assert seen == ["Hello ", "world!"]
    assert resp.text == "Hello world!"
    assert resp.input_tokens == 9
    assert resp.output_tokens == 2


def test_ollama_stream_honors_cancellation() -> None:
    provider = OllamaProvider(model="qwen2.5:7b")
    cancel = threading.Event()
    cancel.set()
    req = LLMRequest(
        task_type="conversational_synthesis",
        prompt="Answer",
        payload={},
        timeout_s=5.0,
        cancel_event=cancel,
    )
    with pytest.raises(OllamaCancelledError):
        provider.generate_stream(req)


def test_intra_sentence_two_group_swap_is_caught() -> None:
    store = EvidenceStore()
    store.add(
        "ev_el", "electronics total", 560.0, "text_to_sql",
        metric="total", group="electronics",
    )
    store.add(
        "ev_ap", "apparel total", 80.0, "text_to_sql",
        metric="total", group="apparel",
    )
    # Valid order
    ok_issues, ok_check = verify_claims_with_context(
        "Electronics generated 560.0 while apparel generated 80.0.", store
    )
    assert ok_issues == []
    assert ok_check.status == "ok"
    # Swapped values inside ONE sentence!
    bad_issues, bad_check = verify_claims_with_context(
        "Electronics generated 80.0 while apparel generated 560.0.", store
    )
    assert bad_check.status == "warn"
    assert len(bad_issues) >= 1
    assert any("mismatch" in msg.lower() for msg in bad_issues)


def test_direction_contradiction_on_negative_diff_is_caught() -> None:
    store = EvidenceStore()
    store.add(
        "ev_diff",
        "retention diff",
        -0.02,
        "ab",
        display="-2.00 pp",
        unit="pp",
    )
    issues, check = verify_claims_with_context(
        "Treatment retention was higher by 2.00 pp.", store
    )
    assert check.status == "warn"
    assert any("direction" in msg.lower() for msg in issues)


def test_stream_live_research_emits_phases_tools_replace_and_cancel() -> None:
    provider = _FakeStreamProvider(
        responses=[
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"enough"}',
            "Dataset has 3 rows and 3 columns.",
        ],
        stream_chunks=["Dataset has ", "9999 rows."],
    )
    events = list(
        stream_live_research(
            _domain_table("ecommerce"),
            "Profile orders",
            use_llm=True,
            research_mode="deep",
            llm_provider_factory=lambda: provider,
            heartbeat_interval_s=0.5,
        )
    )
    joined = "".join(events)
    assert "event: phase" in joined
    assert "Planning" in joined
    assert "Executing tools" in joined
    assert "Validating results" in joined
    assert "Generating answer" in joined
    assert "event: tool" in joined
    assert '"verified": false' in joined
    assert "event: replace" in joined
    assert "event: done" in joined


def test_fast_mode_uses_llm_research_loop_with_tight_limits() -> None:
    provider = _FakeStreamProvider(
        responses=[
            '{"action":"call_tool","tool":"profile","params":{},"goal":"Inspect"}',
            '{"action":"finish"}',
            "Dataset has 3 rows and 3 columns.",
        ],
        stream_chunks=["Dataset has 3 rows and 3 columns."],
    )
    events = list(
        stream_live_research(
            _domain_table("ecommerce"),
            "Profile orders",
            use_llm=True,
            research_mode="fast",
            llm_provider_factory=lambda: provider,
        )
    )
    joined = "".join(events)
    assert '"mode": "llm_research_fast"' in joined
    assert '"plan_mode": "llm_research"' in joined
    assert '"verified": true' in joined
    assert len(provider.calls) >= 2


def test_fast_mode_suggests_deep_research_when_tools_skipped() -> None:
    provider = _FakeStreamProvider(
        responses=[
            '{"action":"finish"}',
            "I could not find retention columns in this table.",
        ],
        stream_chunks=["I could not find retention columns in this table."],
    )
    events = list(
        stream_live_research(
            _domain_table("ecommerce"),
            "Compare D7 retention across variants",
            use_llm=True,
            research_mode="fast",
            llm_provider_factory=lambda: provider,
        )
    )
    joined = "".join(events)
    assert '"suggest_deep_research": true' in joined
    assert "Deep Research" in joined


def test_stream_live_research_stops_when_cancelled() -> None:
    cancel = threading.Event()
    cancel.set()
    provider = _FakeStreamProvider(
        responses=['{"action":"call_tool","tool":"profile","params":{}}']
    )
    events = list(
        stream_live_research(
            _domain_table("ecommerce"),
            "Profile orders",
            use_llm=True,
            research_mode="fast",
            llm_provider_factory=lambda: provider,
            cancel_event=cancel,
        )
    )
    joined = "".join(events)
    assert '"plan_mode": "cancelled"' in joined
    assert '"cancelled": true' in joined
    assert '"verified": false' in joined
    assert len(provider.calls) == 0


def test_analysis_cache_skips_charts_and_isolates_namespaces() -> None:
    cache = AnalysisCache()
    scope_a = MemoryScope(cache=cache, namespace="conv-a")
    scope_b = MemoryScope(cache=cache, namespace="conv-b")
    table = _domain_table("sales")

    p1 = _FakeStreamProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    r1 = run_research_loop(table, "Profile", provider=p1, memory=scope_a)
    assert "(cached)" not in r1.tool_records[0].summary

    # Different namespace does NOT reuse scope_a cache.
    p2 = _FakeStreamProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    r2 = run_research_loop(table, "Profile", provider=p2, memory=scope_b)
    assert "(cached)" not in r2.tool_records[0].summary

    # Same namespace hits cache.
    p3 = _FakeStreamProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    r3 = run_research_loop(table, "Profile", provider=p3, memory=scope_a)
    assert "(cached)" in r3.tool_records[0].summary


@pytest.mark.parametrize("domain", ["ecommerce", "product", "marketing", "sales"])
def test_multi_domain_research_loop_evaluation(domain: str) -> None:
    table = _domain_table(domain)
    provider = _FakeStreamProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    res = run_research_loop(
        table,
        f"Summarize {domain} dataset",
        provider=provider,
        limits=research_mode_limits("fast"),
    )
    assert res.executed_tools == ["profile"]
    assert res.plan_mode == "llm_research"
    assert res.used_fallback is False
    assert res.observations[0]["data"]["rows"] == len(table.rows)
