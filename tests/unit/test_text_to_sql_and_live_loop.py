"""Unit and live API tests for PR #39: Text-to-SQL & live multi-step loop."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from aae.agent.text_to_sql import extract_sql_text, run_text_to_sql
from aae.analytics import AnalyticsTable
from aae.api import create_app
from aae.llm.models import LLMRequest, LLMResponse


class _ScriptedLocalProvider:
    is_external = False
    provider_name = "ollama"
    model = "qwen2.5:7b"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.payloads: list[dict[str, Any]] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.payloads.append(dict(request.payload or {}))
        text = self._responses.pop(0) if self._responses else '{"action":"finish"}'
        return LLMResponse(text=text, input_tokens=12, output_tokens=12)


def _sample_tables() -> dict[str, AnalyticsTable]:
    orders = AnalyticsTable(
        columns=("order_id", "category", "revenue"),
        rows=(
            (1, "electronics", 250.0),
            (2, "apparel", 80.0),
            (3, "electronics", 310.0),
        ),
        source_name="orders.csv",
    )
    return {"orders": orders}


def test_extract_sql_text_strips_fences_and_json() -> None:
    assert (
        extract_sql_text("```sql\nSELECT 1;\n```") == "SELECT 1"
    )
    assert (
        extract_sql_text('{"sql": "SELECT COUNT(*) FROM orders;"}')
        == "SELECT COUNT(*) FROM orders"
    )


def test_text_to_sql_self_corrects_bad_column_name() -> None:
    provider = _ScriptedLocalProvider(
        [
            "SELECT category, SUM(non_existent_col) AS total FROM orders "
            "GROUP BY category",
            "SELECT category, SUM(revenue) AS total FROM orders "
            "GROUP BY category ORDER BY total DESC",
        ]
    )
    result = run_text_to_sql(
        provider,
        question="Total revenue by category",
        tables=_sample_tables(),
        max_retries=2,
    )
    assert result.ok is True
    assert result.attempts == 2
    assert len(result.errors) == 1
    assert "error_to_fix" in provider.payloads[1]
    assert result.query_result is not None
    assert result.query_result.row_count == 2
    assert result.query_result.rows[0]["category"] == "electronics"
    assert result.query_result.rows[0]["total"] == pytest.approx(560.0)


def test_text_to_sql_blocks_unsafe_queries() -> None:
    provider = _ScriptedLocalProvider(
        [
            "SELECT * FROM read_parquet('/etc/passwd')",
            "DROP TABLE orders",
        ]
    )
    result = run_text_to_sql(
        provider,
        question="Read secret file",
        tables=_sample_tables(),
        max_retries=1,
    )
    assert result.ok is False
    assert all("blocked" in err.lower() for err in result.errors)


def test_live_api_agent_runs_multistep_research_loop() -> None:
    provider = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"call_tool","tool":"distribution",'
            '"params":{"column":"revenue","bins":2}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    csv_bytes = (
        b"order_id,category,revenue\n"
        b"1,electronics,250\n"
        b"2,apparel,80\n"
        b"3,electronics,310\n"
    )
    resp = client.post(
        "/api/v1/agent",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
        data={
            "message": "Analyze revenue distribution",
            "use_llm": "true",
            "research_mode": "deep",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan_mode"] == "llm_research"
    assert [t["tool"] for t in body["tools"]] == ["profile", "distribution"]
    assert all(t["verified"] is False for t in body["tools"])
    assert body["verified"] is True


def test_live_api_agent_stream_keeps_intermediate_steps_unverified() -> None:
    provider = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"finish","reason":"enough"}',
        ]
    )
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    csv_bytes = b"order_id,category,revenue\n1,electronics,250\n2,apparel,80\n"
    resp = client.post(
        "/api/v1/agent/stream",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
        data={
            "message": "Profile orders",
            "use_llm": "true",
            "research_mode": "deep",
        },
    )
    assert resp.status_code == 200
    text = resp.text
    assert 'event: plan' in text
    assert '"mode": "llm_research"' in text
    assert 'event: tool' in text
    assert '"verified": false' in text
    assert 'event: validation' in text
    assert 'event: done' in text
    assert '"verified": true' in text


def test_live_api_research_loop_runs_text_to_sql_with_structured_obs() -> None:
    provider = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"text_to_sql",'
            '"params":{"question":"Total revenue by category"}}',
            "SELECT category, SUM(missing_col) AS total FROM dataset "
            "GROUP BY category",
            "SELECT category, SUM(revenue) AS total FROM dataset "
            "GROUP BY category ORDER BY total DESC",
            '{"action":"finish","reason":"got category totals"}',
        ]
    )
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    csv_bytes = (
        b"order_id,category,revenue\n"
        b"1,electronics,250\n"
        b"2,apparel,80\n"
        b"3,electronics,310\n"
    )
    resp = client.post(
        "/api/v1/agent",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
        data={
            "message": "Show total revenue by category",
            "use_llm": "true",
            "research_mode": "deep",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan_mode"] == "llm_research"
    assert [t["tool"] for t in body["tools"]] == ["text_to_sql"]
    assert body["tools"][0]["status"] == "ok"
    assert body["tools"][0]["verified"] is False
    sql_payload = body["workspace_results"]["text_to_sql"]
    assert sql_payload["ok"] is True
    assert sql_payload["attempts"] == 2
    # Final LLM step (payloads[3]) receives structured SQL results in observations.
    obs_list = provider.payloads[3]["observations"]
    assert len(obs_list) == 1
    obs_data = obs_list[0]["data"]
    assert obs_data["ok"] is True
    assert obs_data["attempts"] == 2
    assert obs_data["columns"] == ["category", "total"]
    assert obs_data["rows"][0]["category"] == "electronics"
    assert obs_data["rows"][0]["total"] == pytest.approx(560.0)


def test_research_loop_passes_structured_tool_results_to_llm() -> None:
    provider = _ScriptedLocalProvider(
        [
            '{"action":"call_tool","tool":"profile","params":{}}',
            '{"action":"call_tool","tool":"group_agg",'
            '"params":{"group_by":"category","metric":"revenue","agg":"sum"}}',
            '{"action":"finish","reason":"done"}',
        ]
    )
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    csv_bytes = (
        b"order_id,category,revenue\n"
        b"1,electronics,250\n"
        b"2,apparel,80\n"
        b"3,electronics,310\n"
    )
    resp = client.post(
        "/api/v1/agent",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
        data={
            "message": "Sum revenue by category",
            "use_llm": "true",
            "research_mode": "deep",
        },
    )
    assert resp.status_code == 200
    final_obs = provider.payloads[2]["observations"]
    assert len(final_obs) == 2
    assert final_obs[0]["data"]["rows"] == 3
    assert final_obs[0]["data"]["columns"] == 3
    assert "revenue" in final_obs[0]["data"]["numeric_columns"]
    group_data = final_obs[1]["data"]
    assert group_data["group_by"] == "category"
    assert group_data["metric"] == "revenue"
    assert group_data["agg"] == "sum"
    assert len(group_data["groups"]) == 2
