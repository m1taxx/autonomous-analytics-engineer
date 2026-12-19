"""Unit tests for QueryResult renderers, aae sql, and SQL-backed ab/retention CLI."""

import json
import sqlite3
from pathlib import Path

import pytest

from aae.cli import main
from aae.reporting import render_query_json, render_query_markdown
from aae.sql import QueryResult


def _create_sample_sqlite(db_path: Path) -> Path:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE players ("
            "userid INTEGER, version TEXT, retention_1 INTEGER, "
            "retention_7 INTEGER, sum_gamerounds REAL)"
        )
        conn.executemany(
            "INSERT INTO players VALUES (?, ?, ?, ?, ?)",
            [
                (1, "A", 1, 1, 10.0),
                (2, "A", 0, 0, None),
                (3, "B", 1, 0, 25.0),
                (4, "B", 1, 1, 50.0),
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_render_query_preserves_none_and_truncated() -> None:
    qr = QueryResult(
        columns=("id", "note"),
        rows=((1, None), (2, "ok")),
        row_count=2,
        truncated=True,
        execution_ms=3.25,
        dialect="sqlite",
    )
    payload = json.loads(render_query_json(qr))
    assert payload["truncated"] is True
    assert payload["row_count"] == 2
    assert payload["rows"][0][1] is None

    md = render_query_markdown(qr)
    assert "# SQL Query Result" in md
    assert "truncated" in md.lower()
    assert "—" in md


def test_cli_sql_select_and_truncation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = _create_sample_sqlite(tmp_path / "demo.db")
    code = main(
        [
            "sql",
            "--db",
            str(db_path),
            "--query",
            "SELECT userid, version, sum_gamerounds FROM players ORDER BY userid",
            "--max-rows",
            "2",
            "--format",
            "json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dialect"] == "sqlite"
    assert payload["row_count"] == 2
    assert payload["truncated"] is True
    assert payload["rows"][1][2] is None


def test_cli_sql_blocks_mutations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = _create_sample_sqlite(tmp_path / "demo.db")
    code = main(
        [
            "sql",
            "--db",
            str(db_path),
            "--query",
            "DELETE FROM players",
        ]
    )
    assert code == 1
    assert "Error:" in capsys.readouterr().err


def test_cli_ab_and_retention_from_sqlite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = _create_sample_sqlite(tmp_path / "demo.db")
    code_ab = main(
        [
            "ab",
            "--db",
            str(db_path),
            "--sql",
            "SELECT version, retention_1, retention_7, sum_gamerounds FROM players",
            "--group-col",
            "version",
            "--control",
            "A",
            "--treatment",
            "B",
            "--prop-metrics",
            "retention_1",
            "--cont-metrics",
            "sum_gamerounds",
            "--format",
            "json",
        ]
    )
    assert code_ab == 0
    ab_payload = json.loads(capsys.readouterr().out)
    assert ab_payload["source_name"] == "sql:sqlite"
    assert ab_payload["srm"]["status"] == "ok"

    code_ret = main(
        [
            "retention",
            "--db",
            str(db_path),
            "--sql",
            "SELECT version, retention_1, retention_7 FROM players",
            "--flag-cols",
            "D1=retention_1,D7=retention_7",
            "--cohort-col",
            "version",
            "--format",
            "json",
        ]
    )
    assert code_ret == 0
    ret_payload = json.loads(capsys.readouterr().out)
    assert ret_payload["source_name"] == "sql:sqlite"
    assert ret_payload["total_users"] == 4


def test_cli_conflicting_path_and_sql_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = _create_sample_sqlite(tmp_path / "demo.db")
    csv_path = tmp_path / "dummy.csv"
    csv_path.write_text("version,retention_1\nA,1\n", encoding="utf-8")

    code_both = main(
        [
            "ab",
            str(csv_path),
            "--db",
            str(db_path),
            "--sql",
            "SELECT version, retention_1 FROM players",
            "--group-col",
            "version",
            "--control",
            "A",
            "--treatment",
            "B",
        ]
    )
    assert code_both == 1
    assert "Error:" in capsys.readouterr().err

    code_partial = main(
        [
            "retention",
            "--db",
            str(db_path),
            "--flag-cols",
            "retention_1",
        ]
    )
    assert code_partial == 1
    assert "Error:" in capsys.readouterr().err
