"""Read-only SQL execution engines for SQLite and PostgreSQL contracts."""

import importlib
import math
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from aae.sql.models import QueryResult
from aae.sql.validator import validate_read_only_sql

DEFAULT_MAX_ROWS = 1000
DEFAULT_TIMEOUT_S = 10.0


def _validate_limits(max_rows: int, timeout_s: float) -> None:
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows <= 0:
        raise ValueError("max_rows must be a positive integer.")
    if (
        isinstance(timeout_s, bool)
        or not isinstance(timeout_s, (int, float))
        or not math.isfinite(timeout_s)
        or timeout_s <= 0
    ):
        raise ValueError("timeout_s must be a finite positive number.")


def _fetch_query_result(
    cursor: Any,
    *,
    dialect: str,
    max_rows: int,
    started_at: float,
) -> QueryResult:
    description = cursor.description or ()
    columns = tuple(str(col[0]) for col in description)
    fetched = cursor.fetchmany(max_rows + 1)
    truncated = len(fetched) > max_rows
    rows = tuple(tuple(row) for row in fetched[:max_rows])
    execution_ms = max(0.0, (time.perf_counter() - started_at) * 1000.0)
    return QueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        execution_ms=execution_ms,
        dialect=dialect,
    )


class SQLiteReadOnlyEngine:
    """Read-only SQLite query engine isolating raw DB-API objects."""

    dialect = "sqlite"

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        # Enforce read-only mode at the SQLite connection level as a second
        # defense beyond the SQL text validator.
        self._connection.execute("PRAGMA query_only = ON")

    @classmethod
    def from_file(cls, path: str | Path) -> "SQLiteReadOnlyEngine":
        """Open an existing SQLite database file strictly in read-only mode."""
        db_path = Path(path)
        if not db_path.exists():
            raise FileNotFoundError(f"SQLite database file not found: {db_path}")

        uri = f"file:{quote(str(db_path.resolve()), safe='/:')}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        engine = cls(connection)

        def _hide_path_metadata(
            action: int,
            name: str | None,
            _arg: str | None,
            _database: str | None,
            _source: str | None,
        ) -> int:
            # Table-valued PRAGMA queries can otherwise expose filesystem paths
            # even when the SQL statement starts with SELECT.
            if action == sqlite3.SQLITE_PRAGMA and (name or "").lower() in {
                "database_list",
                "data_store_directory",
                "temp_store_directory",
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(_hide_path_metadata)
        return engine

    @classmethod
    def from_connection(cls, connection: sqlite3.Connection) -> "SQLiteReadOnlyEngine":
        """Wrap an existing SQLite connection (e.g., in-memory database)."""
        return cls(connection)

    def execute(
        self,
        sql: str,
        *,
        max_rows: int = DEFAULT_MAX_ROWS,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> QueryResult:
        """Validate and execute a single read-only query with timeout and row cap."""
        _validate_limits(max_rows, timeout_s)
        safe_sql = validate_read_only_sql(sql)

        deadline = time.monotonic() + timeout_s

        def _check_timeout() -> int:
            return 1 if time.monotonic() > deadline else 0

        started_at = time.perf_counter()
        self._connection.set_progress_handler(_check_timeout, 1000)
        cursor = self._connection.cursor()
        try:
            cursor.execute(safe_sql)
            return _fetch_query_result(
                cursor,
                dialect=self.dialect,
                max_rows=max_rows,
                started_at=started_at,
            )
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc).lower():
                raise TimeoutError(
                    f"SQLite query exceeded timeout of {timeout_s}s."
                ) from exc
            raise
        finally:
            cursor.close()
            self._connection.set_progress_handler(None, 0)

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._connection.close()


def _execute_postgres_readonly(
    database_url: str,
    safe_sql: str,
    *,
    max_rows: int,
    timeout_s: float,
) -> QueryResult:
    try:
        psycopg = importlib.import_module("psycopg")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "PostgreSQL support requires the optional 'psycopg' package. "
            "Install it before connecting with a postgresql:// DATABASE_URL."
        ) from exc

    timeout_ms = max(1, int(timeout_s * 1000))
    started_at = time.perf_counter()
    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
            cursor.execute(safe_sql)
            result = _fetch_query_result(
                cursor,
                dialect="postgresql",
                max_rows=max_rows,
                started_at=started_at,
            )
        conn.rollback()
    return result


def execute_readonly_url(
    database_url: str,
    sql: str,
    *,
    max_rows: int = DEFAULT_MAX_ROWS,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> QueryResult:
    """Execute a validated read-only query against SQLite or PostgreSQL URL."""
    _validate_limits(max_rows, timeout_s)
    safe_sql = validate_read_only_sql(sql)

    if database_url == "sqlite:///:memory:":
        engine = SQLiteReadOnlyEngine.from_connection(sqlite3.connect(":memory:"))
        try:
            return engine.execute(safe_sql, max_rows=max_rows, timeout_s=timeout_s)
        finally:
            engine.close()

    if database_url.startswith("sqlite:///"):
        raw_path = database_url[len("sqlite:///") :]
        engine = SQLiteReadOnlyEngine.from_file(raw_path)
        try:
            return engine.execute(safe_sql, max_rows=max_rows, timeout_s=timeout_s)
        finally:
            engine.close()

    if database_url.startswith(("postgresql://", "postgres://")):
        return _execute_postgres_readonly(
            database_url,
            safe_sql,
            max_rows=max_rows,
            timeout_s=timeout_s,
        )

    raise ValueError(
        "Unsupported DATABASE_URL scheme. Expected sqlite:/// or postgresql://."
    )
