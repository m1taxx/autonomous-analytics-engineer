"""Unit tests for the read-only SQL validator and engine."""

import sqlite3
from pathlib import Path

import pytest

from aae.sql import (
    QueryResult,
    SQLiteReadOnlyEngine,
    SQLValidationError,
    execute_readonly_url,
    validate_read_only_sql,
)


def _seed_memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, score REAL)")
    conn.executemany(
        "INSERT INTO users (id, name, score) VALUES (?, ?, ?)",
        [
            (1, "Alice", 10.0),
            (2, "Bob", 20.0),
            (3, "Charlie", 30.0),
            (4, "Dana", 40.0),
            (5, "Eli", 50.0),
        ],
    )
    conn.commit()
    return conn


def test_select_and_with_cte_allowed() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        res = engine.execute("SELECT id, name FROM users ORDER BY id;")
        assert isinstance(res, QueryResult)
        assert res.dialect == "sqlite"
        assert res.columns == ("id", "name")
        assert res.row_count == 5
        assert res.truncated is False
        assert res.execution_ms >= 0.0
        assert res.rows[0] == (1, "Alice")

        cte = engine.execute(
            "WITH top AS (SELECT name, score FROM users WHERE score >= 40) "
            "SELECT name FROM top ORDER BY name"
        )
        assert cte.columns == ("name",)
        assert cte.rows == (("Dana",), ("Eli",))
    finally:
        engine.close()


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "-- only a comment",
        "INSERT INTO users VALUES (6, 'Zoe', 1.0)",
        "UPDATE users SET score = 0 WHERE id = 1",
        "DELETE FROM users WHERE id = 1",
        "DROP TABLE users",
        "ALTER TABLE users ADD COLUMN age INT",
        "ATTACH DATABASE 'other.db' AS other",
        "DETACH DATABASE other",
        "CREATE TABLE hacked (id INT)",
        "REPLACE INTO users VALUES (1, 'X', 0)",
        "PRAGMA table_info(users)",
        "VACUUM",
        "COPY users TO '/tmp/u.csv'",
        "GRANT SELECT ON users TO public",
        "REVOKE SELECT ON users FROM public",
        "TRUNCATE TABLE users",
        "SELECT 1; DROP TABLE users",
    ],
)
def test_forbidden_and_mutating_sql_blocked(sql: str) -> None:
    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_forbidden_word_inside_string_literal_allowed() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        res = engine.execute(
            "/* safe query */ SELECT 'DELETE me' AS label -- comment"
        )
        assert res.columns == ("label",)
        assert res.rows == (("DELETE me",),)
    finally:
        engine.close()


def test_empty_result_preserves_columns() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        res = engine.execute("SELECT id, name FROM users WHERE id > 999")
        assert res.columns == ("id", "name")
        assert res.rows == ()
        assert res.row_count == 0
        assert res.truncated is False
    finally:
        engine.close()


def test_max_rows_truncation() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        res = engine.execute("SELECT id FROM users ORDER BY id", max_rows=3)
        assert res.row_count == 3
        assert len(res.rows) == 3
        assert res.rows == ((1,), (2,), (3,))
        assert res.truncated is True
    finally:
        engine.close()


def test_sqlite_file_read_only_and_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError, match="missing.db"):
        SQLiteReadOnlyEngine.from_file(missing)

    db_file = tmp_path / "sample.db"
    writer = sqlite3.connect(db_file)
    writer.execute("CREATE TABLE items (id INT, label TEXT)")
    writer.execute("INSERT INTO items VALUES (1, 'book')")
    writer.commit()
    writer.close()

    res = execute_readonly_url(
        f"sqlite:///{db_file.as_posix()}",
        "SELECT id, label FROM items",
    )
    assert res.rows == ((1, "book"),)


def test_sqlite_syntax_error_raises_operational_error() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        with pytest.raises(sqlite3.OperationalError):
            engine.execute("SELECT FROM WHERE")
    finally:
        engine.close()


def test_postgres_url_checks_sql_and_missing_driver() -> None:
    with pytest.raises(SQLValidationError):
        execute_readonly_url(
            "postgresql://user:pass@host/db",
            "DROP TABLE users",
        )

    with pytest.raises(RuntimeError, match="psycopg"):
        execute_readonly_url(
            "postgresql://user:pass@host/db",
            "SELECT 1",
        )


@pytest.mark.parametrize("max_rows, timeout_s", [
    (True, 1.0),
    (0, 1.0),
    (10, float("nan")),
    (10, float("inf")),
    (10, 0.0),
])
def test_sql_engine_rejects_invalid_execution_limits(
    max_rows: int, timeout_s: float
) -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        with pytest.raises(ValueError):
            engine.execute("SELECT 1", max_rows=max_rows, timeout_s=timeout_s)
    finally:
        engine.close()


def test_from_connection_enforces_read_only_mode() -> None:
    conn = _seed_memory_db()
    engine = SQLiteReadOnlyEngine.from_connection(conn)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM users WHERE id = 1")
    finally:
        engine.close()


@pytest.mark.parametrize(
    "sql",
    [
        r"SELECT E'escaped quote: \' DELETE' AS value",
        "SELECT $$ DELETE; DROP TABLE users $$ AS value",
        "SELECT $tag$ DELETE; DROP TABLE users $tag$ AS value",
        'SELECT "DELETE" FROM "users"',
        "SELECT `DELETE` FROM `users`",
        "SELECT [DELETE] FROM [users]",
        "SELECT 1 /* outer /* nested */ still comment */",
    ],
)
def test_sql_scanner_handles_quoted_tokens_and_nested_comments(sql: str) -> None:
    assert validate_read_only_sql(sql) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT load_extension('extension_name')",
        "SELECT readfile('/private/file')",
        "SELECT dblink_connect_u('connection')",
        "SELECT pg_sleep_for('1 hour')",
        'SELECT "load_extension"(\'extension_name\')',
        'SELECT "pg_read_file"(\'/private/file\')',
        "SELECT [load_extension]('extension_name')",
        "SELECT writefile('path', 'data')",
        "SELECT pg_catalog.pg_read_file('/private/file')",
        "SELECT pg_ls_dir('/private')",
        "SELECT lo_import('/private/file')",
        "SELECT lo_export(1, '/private/file')",
        "SELECT set_config('search_path', 'public', false)",
        "SELECT dblink('connection', 'SELECT 1')",
        "SELECT pg_sleep(10)",
    ],
)
def test_dangerous_sql_functions_are_blocked(sql: str) -> None:
    with pytest.raises(SQLValidationError, match="Forbidden function"):
        validate_read_only_sql(sql)
