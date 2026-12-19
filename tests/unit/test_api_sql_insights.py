"""Unit tests for allowlist-gated SQL API and server-configured AI Insights."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aae.api import create_app
from aae.api.helpers import build_server_llm_provider_factory, parse_allowed_dbs
from aae.llm import DisabledProvider, OllamaProvider
from aae.llm.ollama import DEFAULT_OLLAMA_URL


def _create_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE metrics (id INTEGER, label TEXT, value REAL)")
        conn.executemany(
            "INSERT INTO metrics VALUES (?, ?, ?)",
            [(1, "a", 10.5), (2, "b", 20.0), (3, "c", 30.25)],
        )
        conn.commit()
    finally:
        conn.close()
    return path


def test_parse_allowed_dbs_filters_invalid_and_missing(tmp_path: Path) -> None:
    valid_db = _create_db(tmp_path / "analytics.db")
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("nope", encoding="utf-8")

    raw = (
        f"demo={valid_db}, "
        f"badext={txt_file}, "
        f"missing={tmp_path / 'missing.db'}, "
        "broken_entry"
    )
    parsed = parse_allowed_dbs(raw)
    assert list(parsed.keys()) == ["demo"]
    assert parsed["demo"] == valid_db.resolve()


def test_sql_api_lists_aliases_executes_readonly_and_blocks_mutations(
    tmp_path: Path,
) -> None:
    db_path = _create_db(tmp_path / "secret_dir_name.db")
    client = TestClient(create_app(allowed_dbs={"demo": db_path}))

    dbs = client.get("/api/v1/sql/databases")
    assert dbs.status_code == 200
    assert dbs.json() == {"databases": [{"alias": "demo"}]}
    # Raw filesystem path must never leak to clients.
    assert str(db_path) not in dbs.text
    assert "secret_dir_name" not in dbs.text

    ok = client.post(
        "/api/v1/sql",
        json={
            "db_alias": "demo",
            "query": "SELECT id, label, value FROM metrics ORDER BY id",
            "max_rows": 2,
        },
    )
    assert ok.status_code == 200
    payload = ok.json()
    assert payload["columns"] == ["id", "label", "value"]
    assert payload["rows"] == [[1, "a", 10.5], [2, "b", 20.0]]
    assert payload["row_count"] == 2
    assert payload["truncated"] is True

    forbidden = client.post(
        "/api/v1/sql",
        json={"db_alias": "other", "query": "SELECT 1"},
    )
    assert forbidden.status_code == 403

    mut = client.post(
        "/api/v1/sql",
        json={"db_alias": "demo", "query": "DROP TABLE metrics"},
    )
    assert mut.status_code == 400

    # Confirm DB rows remain intact.
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0] == 3
    finally:
        conn.close()


def test_sql_api_deny_by_default_when_unconfigured() -> None:
    client = TestClient(create_app(allowed_dbs={}))
    assert client.get("/api/v1/sql/databases").json() == {"databases": []}
    resp = client.post(
        "/api/v1/sql",
        json={"db_alias": "demo", "query": "SELECT 1"},
    )
    assert resp.status_code == 403


def test_server_llm_provider_factory_uses_env_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AAE_OLLAMA_URL", raising=False)
    monkeypatch.delenv("AAE_OLLAMA_MODEL", raising=False)
    assert isinstance(build_server_llm_provider_factory()(), DisabledProvider)

    monkeypatch.setenv("AAE_OLLAMA_URL", DEFAULT_OLLAMA_URL)
    monkeypatch.setenv("AAE_OLLAMA_MODEL", "llama3.2")
    provider = build_server_llm_provider_factory()()
    assert isinstance(provider, OllamaProvider)
    assert provider.model == "llama3.2"
    assert provider.base_url == DEFAULT_OLLAMA_URL


def test_api_summarize_uses_deterministic_fallback_when_ollama_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AAE_OLLAMA_URL", raising=False)
    client = TestClient(create_app())
    csv_bytes = b"id,value\n1,10\n2,20\n"
    resp = client.post(
        "/api/v1/profile",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
        data={"summarize": "true"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "summary" in body
    assert body["summary"]["used_fallback"] is True
    assert body["summary"]["text"]


def test_sql_api_returns_client_error_for_invalid_queries(tmp_path: Path) -> None:
    db_path = _create_db(tmp_path / "private.db")
    client = TestClient(create_app(allowed_dbs={"demo": db_path}))

    for query in ("SELECT * FROM missing_table", "SELECT FROM"):
        response = client.post(
            "/api/v1/sql", json={"db_alias": "demo", "query": query}
        )
        assert response.status_code == 400
        assert str(db_path) not in response.text

    db_path.unlink()
    response = client.post(
        "/api/v1/sql", json={"db_alias": "demo", "query": "SELECT 1"}
    )
    assert response.status_code == 400
    assert "private.db" not in response.text


def test_sql_api_serializes_blob_and_nonfinite_cells(tmp_path: Path) -> None:
    db_path = _create_db(tmp_path / "analytics.db")
    client = TestClient(create_app(allowed_dbs={"demo": db_path}))

    response = client.post(
        "/api/v1/sql",
        json={"db_alias": "demo", "query": "SELECT X'FF00', 1e999, 42, NULL"},
    )
    assert response.status_code == 200
    assert response.json()["rows"] == [["0xff00", None, 42, None]]


def test_sql_api_blocks_path_metadata_but_allows_schema_introspection(
    tmp_path: Path,
) -> None:
    db_path = _create_db(tmp_path / "private.db")
    client = TestClient(create_app(allowed_dbs={"demo": db_path}))

    denied = client.post(
        "/api/v1/sql",
        json={"db_alias": "demo", "query": "SELECT * FROM pragma_database_list"},
    )
    assert denied.status_code == 400
    assert "private.db" not in denied.text

    allowed = client.post(
        "/api/v1/sql",
        json={
            "db_alias": "demo",
            "query": "SELECT name FROM pragma_table_info('metrics')",
        },
    )
    assert allowed.status_code == 200
    assert allowed.json()["rows"] == [["id"], ["label"], ["value"]]
