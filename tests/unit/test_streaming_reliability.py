"""Regression tests for streaming reliability, partial preservation & fallbacks."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from aae.agent.evidence import EvidenceStore, populate_evidence_from_payload
from aae.agent.live_research import stream_live_research
from aae.agent.models import ToolExecutionRecord, research_mode_limits
from aae.agent.research_runner import ResearchLoopResult
from aae.agent.synthesis import synthesize_research_answer
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse


class _StreamProvider:
    provider_name = "ollama"
    model = "qwen2.5:7b"
    is_external = False

    def __init__(
        self,
        chunks: list[str],
        *,
        error: Exception | None = None,
        plan_responses: list[str] | None = None,
    ) -> None:
        self._chunks = chunks
        self._error = error
        self._plan_responses = list(plan_responses or [])
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self._error is not None:
            raise self._error
        if self._plan_responses:
            return LLMResponse(text=self._plan_responses.pop(0))
        return LLMResponse(text="".join(self._chunks))

    def generate_stream(
        self,
        request: LLMRequest,
        *,
        on_token: Callable[[str], None] | None = None,
        cancel_event: Any = None,
    ) -> LLMResponse:
        self.calls += 1
        for chunk in self._chunks:
            if on_token is not None:
                on_token(chunk)
        if self._error is not None:
            raise self._error
        return LLMResponse(text="".join(self._chunks))


def _sample_result_and_store() -> tuple[ResearchLoopResult, EvidenceStore, dict]:
    payload = {
        "source_name": "cookie_cats.csv",
        "rows": 100,
        "columns": 4,
        "duplicate_rows": 0,
        "ab_report": {
            "control_group": "gate_30",
            "treatment_group": "gate_40",
            "alpha": 0.05,
            "srm": {"status": "ok", "p_value": 0.52},
            "proportion_tests": [
                {
                    "metric": "retention_1",
                    "control_rate": 0.45,
                    "treatment_rate": 0.44,
                    "diff": -0.01,
                    "p_adjusted": 0.12,
                    "significant": False,
                }
            ],
            "continuous_tests": [],
        },
        "retention_report": None,
    }
    store = EvidenceStore()
    populate_evidence_from_payload(store, payload, ["profile", "ab"])
    res = ResearchLoopResult(
        plan_mode="fast_deterministic",
        iterations=1,
        executed_tools=["profile", "ab"],
        tool_records=[
            ToolExecutionRecord(tool="profile", status="ok", summary="100 rows."),
            ToolExecutionRecord(tool="ab", status="ok", summary="A/B finished."),
        ],
        observations=[],
        ctx=payload,
    )
    return res, store, payload


def _parse_sse(chunks: list[str]) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for raw in chunks:
        name = "message"
        data = ""
        for line in raw.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if data:
            events.append((name, json.loads(data)))
    return events


def test_verification_failure_preserves_verified_sentence_and_rich_fallback() -> None:
    res, store, payload = _sample_result_and_store()
    provider = _StreamProvider(
        [
            "Dataset has [[ev_rows]] rows. ",
            "Retention spiked by 999.9% unexpectedly.",
        ]
    )

    synth = synthesize_research_answer(
        provider,
        question="Compare gate_30 and gate_40 retention.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )

    assert provider.calls == 1
    assert synth.verified is False
    assert synth.used_fallback is True
    assert synth.fallback_reason == "unsupported_number"
    assert synth.partial_preserved is True
    assert "Dataset has 100 rows." in synth.text
    assert "999.9%" not in synth.text
    assert "- **profile**" not in synth.text
    assert "A/B test" in synth.text


def test_timeout_preserves_completed_verified_prefix_and_drops_incomplete() -> None:
    res, store, payload = _sample_result_and_store()
    provider = _StreamProvider(
        [
            "Датасет содержит [[ev_rows]] строк. ",
            "По группе gate_30 удержание составляет 44",
        ],
        error=TimeoutError("Ollama stream exceeded deadline (45.0s)."),
    )

    synth = synthesize_research_answer(
        provider,
        question="Сравни retention для gate_30 и gate_40.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
        on_token=lambda _tok: None,
    )

    assert synth.verified is False
    assert synth.used_fallback is True
    assert synth.fallback_reason == "timeout"
    assert synth.partial_preserved is True
    assert "Датасет содержит 100 строк." in synth.text
    assert "таймаут" in synth.text.lower()
    assert "составляет 44" not in synth.text
    assert "- **profile**" not in synth.text


def test_provider_error_returns_ru_analytical_summary_with_reason() -> None:
    res, store, payload = _sample_result_and_store()
    provider = _StreamProvider(
        [],
        error=RuntimeError("Ollama is unreachable: connection refused"),
    )

    synth = synthesize_research_answer(
        provider,
        question="Проверь результаты A/B теста.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
    )

    assert synth.used_fallback is True
    assert synth.fallback_reason == "provider_error"
    assert "Ошибка локальной модели" in synth.text
    assert "100" in synth.text
    assert "- **profile**" not in synth.text


def test_stream_live_research_emits_preliminary_replace_and_reason() -> None:
    table = AnalyticsTable(
        columns=("user_id", "version", "retention_1", "retention_7"),
        rows=(
            (1, "gate_30", 1, 0),
            (2, "gate_30", 0, 0),
            (3, "gate_40", 1, 1),
            (4, "gate_40", 1, 0),
        ),
        source_name="cookie_cats.csv",
    )
    provider = _StreamProvider(
        [
            "Dataset has [[ev_rows]] rows. ",
            "Sales jumped 777.7% yesterday.",
        ],
        plan_responses=[
            '{"action":"call_tool","tool":"profile","params":{},"goal":"Inspect"}',
            '{"action":"finish"}',
        ],
    )

    events = _parse_sse(
        list(
            stream_live_research(
                table,
                "Compare retention across versions.",
                use_llm=True,
                research_mode="fast",
                llm_provider_factory=lambda: provider,
            )
        )
    )

    fast_limits = research_mode_limits("fast")
    assert fast_limits.timeout_s == 90.0
    assert fast_limits.max_iterations == 2
    assert fast_limits.max_tool_calls == 2
    assert provider.calls >= 2

    tokens = [data for name, data in events if name == "token"]
    replaces = [data for name, data in events if name == "replace"]
    dones = [data for name, data in events if name == "done"]

    assert tokens and all(t.get("preliminary") is True for t in tokens)
    assert tokens and all(t.get("verified") is False for t in tokens)
    assert len(replaces) == 1
    assert replaces[0]["preliminary"] is False
    assert replaces[0]["verified"] is False
    assert replaces[0]["fallback_reason"] == "unsupported_number"
    assert replaces[0]["partial_preserved"] is True
    assert "Dataset has 4 rows." in replaces[0]["text"]
    assert "777.7%" not in replaces[0]["text"]
    assert len(dones) == 1
    assert dones[0]["fallback_reason"] == "unsupported_number"
    assert dones[0]["partial_preserved"] is True


def test_fast_mode_budget_choices_and_full_remaining_llm_timeout(
    monkeypatch: Any,
) -> None:
    import pytest

    from aae.agent.models import research_mode_limits

    for choice in (60, 90, 120):
        limits = research_mode_limits("fast", fast_timeout_s=choice)
        assert limits.timeout_s == float(choice)
        assert limits.llm_timeout_s == min(float(choice), 60.0)
        assert limits.max_iterations == 2
        assert limits.max_tool_calls == 2
        assert limits.max_plan_retries == 1
        # Preserved when passed back as base to stream_live_research
        nested = research_mode_limits("fast", base=limits)
        assert nested.timeout_s == float(choice)
        assert nested.llm_timeout_s == min(float(choice), 60.0)

    monkeypatch.setenv("AAE_FAST_BUDGET_S", "90")
    env_limits = research_mode_limits("fast")
    assert env_limits.timeout_s == 90.0
    assert env_limits.llm_timeout_s == 60.0

    with pytest.raises(ValueError, match="Fast Mode budget"):
        research_mode_limits("fast", fast_timeout_s=45)


def test_partial_fallback_drops_intros_headings_and_bare_list_numbers() -> None:
    res, store, payload = _sample_result_and_store()
    provider = _StreamProvider(
        [
            "Вот результаты анализа:\n",
            "### Retention\n",
            "1.\n",
            "Датасет содержит [[ev_rows]] строк. ",
            "2) **Вывод**:",
        ],
        error=TimeoutError("Ollama stream exceeded deadline (90.0s)."),
    )

    synth = synthesize_research_answer(
        provider,
        question="Сравни retention.",
        result=res,
        store=store,
        payload=payload,
        max_repair_attempts=0,
        on_token=lambda _tok: None,
    )

    assert synth.fallback_reason == "timeout"
    assert synth.partial_preserved is True
    assert "Датасет содержит 100 строк." in synth.text
    assert "Вот результаты анализа:" not in synth.text
    assert "### Retention" not in synth.text
    assert "2) **Вывод**:" not in synth.text
    assert "\n1.\n" not in synth.text


def test_synthesis_prompt_limits_answer_to_150_200_words() -> None:
    from aae.agent.synthesis import _REPAIR_PROMPT, _SYNTHESIS_PROMPT

    assert "150-200 words" in _SYNTHESIS_PROMPT
    assert "150-200 words" in _REPAIR_PROMPT
