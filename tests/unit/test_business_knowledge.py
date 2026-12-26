"""User-confirmed definitions are persistent, isolated, and not evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from aae.agent.artifacts import compute_dataset_fingerprint
from aae.agent.knowledge import BusinessKnowledgeStore, schema_bound_knowledge
from aae.agent.memory import AnalysisCache, MemoryScope
from aae.agent.models import AgentLimits
from aae.agent.research_runner import run_research_loop
from aae.analytics import AnalyticsTable
from aae.llm.models import LLMRequest, LLMResponse

_OWNER = "a" * 32
_SCOPE = "b" * 64
_FIELD = {
    "table": "dataset", "column": "price", "role": "measure",
    "meaning": "Confirmed net amount",
}


def test_persistence_and_isolation(tmp_path: Path) -> None:
    path = tmp_path / "knowledge.sqlite"
    store = BusinessKnowledgeStore(path)
    saved = store.save(_OWNER, _SCOPE, "fields", _FIELD)
    assert saved["status"] == "user_confirmed_definition"
    reopened = BusinessKnowledgeStore(path)
    assert reopened.list(_OWNER, _SCOPE) == [saved]
    assert reopened.list(_OWNER, "c" * 64) == []
    assert reopened.list("d" * 32, _SCOPE) == []
    updated = reopened.save(
        _OWNER, _SCOPE, "fields", {**_FIELD, "meaning": "Updated net amount"}
    )
    assert updated["id"] == saved["id"]
    assert reopened.list(_OWNER, _SCOPE) == [updated]
    assert not reopened.delete("d" * 32, _SCOPE, saved["id"])
    assert reopened.delete(_OWNER, _SCOPE, saved["id"])
    assert not BusinessKnowledgeStore(path).list(_OWNER, _SCOPE)


def test_revalidates_schema_and_refuses_injected_values() -> None:
    store = BusinessKnowledgeStore()
    with pytest.raises(ValueError):
        store.save(_OWNER, _SCOPE, "fields", {**_FIELD, "value": 100})
    store.save(_OWNER, _SCOPE, "fields", _FIELD)
    entries = store.list(_OWNER, _SCOPE)
    valid = schema_bound_knowledge(entries, {
        "dataset": {"columns": [{"name": "price", "type": "numeric"}]},
    })
    assert valid["fields"][0]["status"] == "user_confirmed_definition"
    assert "evidence_id" not in valid["fields"][0]
    missing = schema_bound_knowledge(entries, {
        "dataset": {"columns": [{"name": "different", "type": "numeric"}]},
    })
    assert missing["fields"] == []
    assert missing["warnings"]


def test_chat_deletion_also_removes_business_knowledge(tmp_path: Path) -> None:
    path = tmp_path / "knowledge.sqlite"
    cache = AnalysisCache(path)
    cache.knowledge.save(_OWNER, _SCOPE, "fields", _FIELD)
    cache.knowledge.save("d" * 32, _SCOPE, "fields", _FIELD)
    assert cache.clear_conversation(_OWNER)
    reopened = AnalysisCache(path)
    assert reopened.knowledge.list(_OWNER, _SCOPE) == []
    assert len(reopened.knowledge.list("d" * 32, _SCOPE)) == 1


class _Provider:
    def __init__(self, external: bool = False) -> None:
        self.is_external = external
        self.payloads: list[dict[str, Any]] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.payloads.append(dict(request.payload or {}))
        return LLMResponse(
            text='{"action":"call_tool","tool":"profile","params":{},'
                 '"finish_after":true}',
            input_tokens=10, output_tokens=10,
        )


def test_local_planner_receives_only_confirmed_definitions() -> None:
    table = AnalyticsTable(
        columns=("price",), rows=((10,), (20,)), source_name="orders.csv"
    )
    memory = MemoryScope(AnalysisCache(), "file_and_sheet", _OWNER)
    scope = memory.bind_dataset(compute_dataset_fingerprint(table)).scope_id
    memory.cache.knowledge.save(_OWNER, scope, "fields", _FIELD)
    local = _Provider()
    result = run_research_loop(
        table, "Describe data", provider=local, memory=memory,
        limits=AgentLimits(max_iterations=3, max_tool_calls=3),
    )
    state = local.payloads[0]["research_state"]
    assert state["confirmed_knowledge"]["fields"][0]["meaning"] == _FIELD["meaning"]
    assert not state["available_evidence_ids"]
    assert result.ctx["knowledge_scope"] == scope
    timeline = next(s for s in result.timeline_steps
                    if s["action"] == "business_knowledge")
    assert timeline["verified"] is False

    cloud = _Provider(external=True)
    run_research_loop(
        table, "Describe data", provider=cloud, memory=memory,
        allow_external=True, limits=AgentLimits(max_iterations=3, max_tool_calls=3),
    )
    assert cloud.payloads
    assert "Confirmed net amount" not in str(cloud.payloads)
    assert "confirmed_knowledge" not in str(cloud.payloads)


def test_explicit_confirmation_endpoint(tmp_path: Path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from aae.api.app import create_app

    monkeypatch.setenv("AAE_RESEARCH_MEMORY_PATH", str(tmp_path / "knowledge.sqlite"))
    path = f"/api/v1/agent/knowledge/{_OWNER}/{_SCOPE}"
    with TestClient(create_app()) as client:
        body = {"kind": "fields", "definition": _FIELD, "confirmed": False}
        assert client.post(path, json=body).status_code == 400
        assert client.get(path).json()["entries"] == []
        entry = client.post(path, json={**body, "confirmed": True}).json()
        assert entry["status"] == "user_confirmed_definition"
        assert client.get(path).json()["entries"] == [entry]
        assert client.delete(path + "/" + entry["id"]).json() == {"deleted": True}
        assert client.get(path).json()["entries"] == []
