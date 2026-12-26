"""Durable cache regression tests: restart, scope isolation, and deletion."""

import sqlite3
from pathlib import Path

from aae.agent.memory import AnalysisCache, MemoryScope, upload_scope


def _scope(cache: AnalysisCache, owner: str, dataset: str) -> MemoryScope:
    return MemoryScope(cache, owner, owner).bind_dataset(dataset)


def _remember(scope: MemoryScope) -> None:
    scope.remember_result(
        "group_agg", {"metric": "revenue"},
        ctx={"workspace_results": {"group_agg": {"groups": [{"value": 15.0}]}}},
        summary="Revenue grouped", goal="Compare regions",
        facts=[{"label": "Revenue", "display": "15"}],
        execution_id="old_execution", step_id="old_step",
    )


def test_restart_and_scope_isolation(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite"
    owner = "a" * 32
    scope = _scope(AnalysisCache(path), owner, "dataset_a")
    _remember(scope)
    scope.remember_hypothesis({
        "text": "Revenue differs", "criterion": {"metric": "revenue"},
        "status": "criterion_met", "evidence_ids": ["old_id"],
    })
    scope.remember_query("SELECT 1", max_rows=20, goal="SQL", summary="Result")
    reopened = AnalysisCache(path)
    restored = _scope(reopened, owner, "dataset_a")
    cached = reopened.get(restored.research_key("group_agg", {"metric": "revenue"}))
    assert cached and cached["validated"]
    assert cached["ctx"]["workspace_results"]["group_agg"]["groups"][0]["value"] == 15
    assert restored.previous_results()[0]["tool"] == "group_agg"
    assert len(restored.previous_results()) == 1  # SQL replay remains ephemeral.
    assert restored.previous_hypotheses()[0]["status"] == "criterion_met"
    assert "evidence_ids" not in restored.previous_hypotheses()[0]
    assert _scope(reopened, owner, "dataset_b").previous_results() == []
    assert _scope(reopened, "b" * 32, "dataset_a").previous_results() == []


def test_delete_and_expiry(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite"
    cache = AnalysisCache(path)
    _remember(_scope(cache, "a" * 32, "dataset"))
    _remember(_scope(cache, "b" * 32, "dataset"))
    assert cache.clear_conversation("a" * 32)
    reopened = AnalysisCache(path)
    assert not _scope(reopened, "a" * 32, "dataset").previous_results()
    assert _scope(reopened, "b" * 32, "dataset").previous_results()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE research_memory_v1 SET expires = 1")
    assert not _scope(AnalysisCache(path), "b" * 32, "dataset").previous_results()


def test_upload_identity_changes_with_content_and_sheet(tmp_path: Path) -> None:
    file = tmp_path / "data.csv"
    file.write_text("a\n1\n", encoding="utf-8")
    cache = AnalysisCache(tmp_path / "memory.sqlite")
    owner = "a" * 32
    first = upload_scope(cache, owner, file, "Sheet1")
    assert first
    _remember(first)
    same = upload_scope(
        AnalysisCache(tmp_path / "memory.sqlite"), owner, file, "Sheet1"
    )
    assert same and same.previous_results()
    other_sheet = upload_scope(cache, owner, file, "Sheet2")
    assert other_sheet and not other_sheet.previous_results()
    file.write_text("a\n2\n", encoding="utf-8")
    changed = upload_scope(cache, owner, file, "Sheet1")
    assert changed and not changed.previous_results()


def test_database_unavailable_does_not_break_calculations(tmp_path: Path) -> None:
    path = tmp_path / "directory"
    path.mkdir()
    scope = _scope(AnalysisCache(path), "a" * 32, "dataset")
    _remember(scope)
    assert scope.previous_results()


def test_delete_endpoint_removes_only_requested_scope(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from aae.api.app import create_app

    path = tmp_path / "memory.sqlite"
    monkeypatch.setenv("AAE_RESEARCH_MEMORY_PATH", str(path))
    cache = AnalysisCache(path)
    _remember(_scope(cache, "a" * 32, "dataset"))
    _remember(_scope(cache, "b" * 32, "dataset"))
    with TestClient(create_app()) as client:
        assert client.delete("/api/v1/agent/memory/invalid").status_code == 400
        assert client.delete("/api/v1/agent/memory/" + "a" * 32).json() == {"ok": True}
    reopened = AnalysisCache(path)
    assert not _scope(reopened, "a" * 32, "dataset").previous_results()
    assert _scope(reopened, "b" * 32, "dataset").previous_results()
