"""Unit tests for the optional stdio MCP server and filesystem boundaries."""

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from aae.mcp import create_mcp_server, resolve_allowed_path  # noqa: E402
from aae.mcp.server import _strict_json_safe  # noqa: E402


def _write_sample_csv(path: Path) -> Path:
    path.write_text(
        "version,retention_1,retention_7,sum_gamerounds\n"
        "gate_30,1,1,20\n"
        "gate_30,0,0,5\n"
        "gate_40,1,0,10\n"
        "gate_40,0,0,2\n",
        encoding="utf-8",
    )
    return path


def _write_sample_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE items (id INTEGER, name TEXT)")
        conn.executemany(
            "INSERT INTO items VALUES (?, ?)",
            [(1, "a"), (2, "b"), (3, "c")],
        )
        conn.commit()
    finally:
        conn.close()
    return path


def test_resolve_allowed_path_security_boundaries(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()

    inside_csv = _write_sample_csv(allowed / "data.csv")
    _write_sample_csv(outside / "secret.csv")

    # Deny-by-default when allowed_roots is empty.
    with pytest.raises(PermissionError):
        resolve_allowed_path(inside_csv, ())

    # Valid path resolves cleanly.
    assert resolve_allowed_path(inside_csv, [allowed]) == inside_csv.resolve()

    # Relative path traversal outside allowed_roots is blocked.
    traversal = allowed / ".." / "outside" / "secret.csv"
    with pytest.raises(PermissionError):
        resolve_allowed_path(traversal, [allowed])

    # Missing file fails clearly.
    with pytest.raises(FileNotFoundError):
        resolve_allowed_path(allowed / "missing.csv", [allowed])

    # Disallowed extension fails clearly.
    txt_file = allowed / "note.txt"
    txt_file.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file extension"):
        resolve_allowed_path(txt_file, [allowed])


def test_resolve_allowed_path_blocks_symlink_escape(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    outside_csv = _write_sample_csv(outside / "secret.csv")

    link = allowed / "escape.csv"
    try:
        link.symlink_to(outside_csv)
    except OSError:
        pytest.skip("OS policy does not permit creating symlinks here.")
    with pytest.raises(PermissionError):
        resolve_allowed_path(link, [allowed])


def test_mcp_server_registers_all_five_tools(tmp_path: Path) -> None:
    server = create_mcp_server(allowed_roots=[tmp_path])
    tools = asyncio.run(server.list_tools())
    names = {tool.name for tool in tools}
    assert names == {
        "profile_dataset",
        "validate_dataset",
        "evaluate_ab",
        "compute_retention",
        "query_sqlite_readonly",
    }


def test_mcp_strict_json_safe_strips_non_finite() -> None:
    cleaned = _strict_json_safe(
        {
            "a": float("nan"),
            "b": float("inf"),
            "c": [1, float("-inf"), None, "ok"],
        }
    )
    assert cleaned == {"a": None, "b": None, "c": [1, None, None, "ok"]}
    assert json.dumps(cleaned, allow_nan=False)


def test_mcp_tools_execute_and_enforce_sql_limits(tmp_path: Path) -> None:
    csv_path = _write_sample_csv(tmp_path / "players.csv")
    db_path = _write_sample_db(tmp_path / "sample.db")
    server = create_mcp_server(allowed_roots=[tmp_path], max_sql_rows=2)

    profile_res = asyncio.run(
        server.call_tool("profile_dataset", {"path": str(csv_path)})
    )
    assert profile_res is not None

    val_res = asyncio.run(
        server.call_tool(
            "validate_dataset",
            {
                "path": str(csv_path),
                "schema_dict": {
                    "name": "players",
                    "columns": [{"name": "version", "dtype": "str"}],
                },
            },
        )
    )
    assert val_res is not None

    ab_res = asyncio.run(
        server.call_tool(
            "evaluate_ab",
            {
                "path": str(csv_path),
                "group_column": "version",
                "control_group": "gate_30",
                "treatment_group": "gate_40",
                "proportion_metrics": ["retention_1"],
            },
        )
    )
    assert ab_res is not None

    ret_res = asyncio.run(
        server.call_tool(
            "compute_retention",
            {
                "path": str(csv_path),
                "flag_columns": {"D1": "retention_1"},
                "cohort_column": "version",
            },
        )
    )
    assert ret_res is not None

    sql_ok = asyncio.run(
        server.call_tool(
            "query_sqlite_readonly",
            {
                "db_path": str(db_path),
                "sql": "SELECT id, name FROM items ORDER BY id",
                "max_rows": 2,
            },
        )
    )
    assert sql_ok is not None

    # Exceeding server max_sql_rows must fail (wrapped by MCPServer error handler).
    with pytest.raises(Exception, match="query_sqlite_readonly"):
        asyncio.run(
            server.call_tool(
                "query_sqlite_readonly",
                {
                    "db_path": str(db_path),
                    "sql": "SELECT id FROM items",
                    "max_rows": 10,
                },
            )
        )

    # Mutating SQL must fail and leave the database unmodified.
    with pytest.raises(Exception, match="query_sqlite_readonly"):
        asyncio.run(
            server.call_tool(
                "query_sqlite_readonly",
                {
                    "db_path": str(db_path),
                    "sql": "DELETE FROM items",
                    "max_rows": 2,
                },
            )
        )


def test_mcp_strict_json_safe_encodes_bytes_as_hex() -> None:
    cleaned = _strict_json_safe({"blob": b"\xde\xad\xbe\xef", "nested": [b"\x01"]})
    assert cleaned == {"blob": "0xdeadbeef", "nested": ["0x01"]}
    assert json.dumps(cleaned, allow_nan=False)


def test_mcp_server_validates_resource_limit_config(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_response_bytes"):
        create_mcp_server(allowed_roots=[tmp_path], max_response_bytes=0)
    with pytest.raises(ValueError, match="max_table_rows"):
        create_mcp_server(allowed_roots=[tmp_path], max_table_rows=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="max_sql_length"):
        create_mcp_server(allowed_roots=[tmp_path], max_sql_length=-10)


def test_mcp_enforces_response_row_and_sql_length_limits(tmp_path: Path) -> None:
    csv_path = _write_sample_csv(tmp_path / "players.csv")
    db_path = _write_sample_db(tmp_path / "sample.db")

    # Tiny response byte cap rejects oversized payloads.
    small_resp_server = create_mcp_server(
        allowed_roots=[tmp_path],
        max_response_bytes=32,
    )
    with pytest.raises(Exception, match="profile_dataset"):
        asyncio.run(
            small_resp_server.call_tool("profile_dataset", {"path": str(csv_path)})
        )
    with pytest.raises(Exception, match="query_sqlite_readonly"):
        asyncio.run(
            small_resp_server.call_tool(
                "query_sqlite_readonly",
                {"db_path": str(db_path), "sql": "SELECT id, name FROM items"},
            )
        )

    # Row cap rejects tables exceeding max_table_rows across analytics tools.
    small_rows_server = create_mcp_server(
        allowed_roots=[tmp_path],
        max_table_rows=2,
    )
    with pytest.raises(Exception, match="validate_dataset"):
        asyncio.run(
            small_rows_server.call_tool(
                "validate_dataset",
                {
                    "path": str(csv_path),
                    "schema_dict": {
                        "name": "players",
                        "columns": [{"name": "version", "dtype": "str"}],
                    },
                },
            )
        )
    with pytest.raises(Exception, match="evaluate_ab"):
        asyncio.run(
            small_rows_server.call_tool(
                "evaluate_ab",
                {
                    "path": str(csv_path),
                    "group_column": "version",
                    "control_group": "gate_30",
                    "treatment_group": "gate_40",
                    "proportion_metrics": ["retention_1"],
                },
            )
        )
    with pytest.raises(Exception, match="compute_retention"):
        asyncio.run(
            small_rows_server.call_tool(
                "compute_retention",
                {
                    "path": str(csv_path),
                    "flag_columns": {"D1": "retention_1"},
                    "cohort_column": "version",
                },
            )
        )

    # SQL length cap rejects overly long queries before execution.
    short_sql_server = create_mcp_server(
        allowed_roots=[tmp_path],
        max_sql_length=25,
    )
    with pytest.raises(Exception, match="query_sqlite_readonly"):
        asyncio.run(
            short_sql_server.call_tool(
                "query_sqlite_readonly",
                {
                    "db_path": str(db_path),
                    "sql": "SELECT id, name FROM items WHERE id > 0 ORDER BY id",
                },
            )
        )

    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        assert count == 3
    finally:
        conn.close()
