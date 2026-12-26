"""Exercise row-free relationship diagnostics and multi-file SQL planning."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from aae.agent.schema import (
    build_candidate_join_hints,
    build_warehouse_schema_metadata,
    profile_join_candidates,
)
from aae.analytics import AnalyticsTable
from aae.api import create_app
from aae.api.app import _extra_table_alias
from aae.llm.models import LLMRequest, LLMResponse


def _table(values):
    return AnalyticsTable(
        columns=("customer_id",), rows=tuple((v,) for v in values),
        source_name="data.csv",
    )


def test_join_grain_and_missing_keys():
    left = _table(["private-key", "private-key", "second", None])
    right = _table(["private-key", "private-key", "third", ""])
    tables = {"orders": left, "dataset": left, "customers": right}
    hints = build_candidate_join_hints(tables, build_warehouse_schema_metadata(tables))
    assert len(hints) == 1
    result = profile_join_candidates(tables, hints)[0]
    assert result["cardinality"] == "many_to_many"
    assert result["inner_join_rows"] == 4
    assert result["left_unmatched_rows"] == result["right_unmatched_rows"] == 2
    assert result["left_missing_keys"] == result["right_missing_keys"] == 1
    assert result["repeats_left_rows"] and result["repeats_right_rows"]
    assert "private-key" not in json.dumps(result)
    skipped = profile_join_candidates(tables, hints, scan_budget=2)[0]
    assert skipped["scan"] == "sample_only" and "cardinality" not in skipped


def test_full_scan_catches_duplicate_outside_sample():
    tables = {"a": _table(range(600)), "b": _table([*range(600), 512])}
    hints = build_candidate_join_hints(tables, build_warehouse_schema_metadata(tables))
    result = profile_join_candidates(tables, hints)[0]
    assert result["cardinality"] == "one_to_many"
    assert result["inner_join_rows"] == 601
    assert result["repeats_left_rows"] and not result["repeats_right_rows"]


def test_reserved_and_colliding_upload_names():
    tables = {"sales": _table([1]), "sales_2": _table([2])}
    assert _extra_table_alias("Sales.csv", tables) == "sales_3"
    assert _extra_table_alias("dataset.csv", tables) == "dataset_2"


class _JoinProvider:
    is_external = False
    model = "scripted"
    provider_name = "ollama"

    def __init__(self):
        self.hints = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        if request.task_type == "agent_research_step":
            self.hints.append(request.payload.get("candidate_joins"))
            if len(self.hints) == 1:
                answer = json.dumps({
                    "action": "call_tool", "tool": "text_to_sql",
                    "params": {"question": "Sum revenue by region"},
                })
            else:
                answer = '{"action":"finish","evidence_sufficient":true}'
        elif request.task_type == "text_to_sql":
            self.hints.append(request.payload.get("candidate_joins"))
            answer = (
                "SELECT c.region, SUM(o.revenue) AS total FROM orders o "
                "JOIN customers c ON c.customer_id = o.customer_id "
                "GROUP BY c.region ORDER BY c.region"
            )
        else:
            answer = "Grouped the matched orders by region."
        return LLMResponse(text=answer, input_tokens=10, output_tokens=10)


def test_workspace_upload_join_reaches_planner_and_sql():
    provider = _JoinProvider()
    client = TestClient(create_app(llm_provider_factory=lambda: provider))
    response = client.post(
        "/api/v1/agent",
        files=[
            ("file", ("orders.csv", b"customer_id,revenue\na,3\na,7\nb,8\n",
                      "text/csv")),
            ("extra_files", ("customers.csv", b"customer_id,region\na,east\nb,west\n",
                             "text/csv")),
        ],
        data={"message": "Sum revenue by region using SQL.",
              "use_llm": "true", "research_mode": "deep"},
    )
    assert response.status_code == 200
    body = response.json()
    assert provider.hints[0] and provider.hints[0] == provider.hints[1]
    assert provider.hints[0][0]["cardinality"] == "many_to_one"
    assert any(s["action"] == "join_context" for s in body["timeline"])
    result = body["workspace_results"]["text_to_sql"]["result"]
    assert {row["region"]: row["total"] for row in result["rows"]} == {
        "east": 10, "west": 8,
    }
