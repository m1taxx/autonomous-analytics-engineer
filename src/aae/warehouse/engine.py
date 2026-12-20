"""Isolated multi-table SQL warehouse (DuckDB primary, SQLite fallback)."""

from __future__ import annotations

import importlib.util
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aae.analytics import AnalyticsTable
from aae.sql.validator import validate_read_only_sql

_SAFE_TABLE_NAME_RE = re.compile(r"[^a-zA-Z0-9_]+")


class WarehouseDependencyError(RuntimeError):
    """Raised when an optional .[warehouse] dependency is not installed."""


class WarehouseTimeoutError(TimeoutError):
    """Raised when a warehouse SQL query exceeds timeout_s."""


@dataclass(frozen=True)
class WarehouseQueryResult:
    """Result returned by a validated read-only multi-table warehouse query."""

    engine: str
    sql: str
    columns: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    row_count: int
    truncated: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "sql": self.sql,
            "columns": list(self.columns),
            "rows": [dict(r) for r in self.rows],
            "row_count": self.row_count,
            "truncated": self.truncated,
        }


def is_duckdb_available() -> bool:
    return importlib.util.find_spec("duckdb") is not None


def is_parquet_available() -> bool:
    return (
        importlib.util.find_spec("pyarrow") is not None
        or importlib.util.find_spec("duckdb") is not None
    )


def get_warehouse_status() -> dict[str, Any]:
    duck = is_duckdb_available()
    parquet = is_parquet_available()
    return {
        "duckdb_available": duck,
        "parquet_available": parquet,
        "default_engine": "duckdb" if duck else "sqlite",
        "supported_formats": [
            "csv",
            "xlsx",
            "sqlite",
            "postgresql",
            *(["parquet", "duckdb"] if parquet or duck else []),
        ],
        "install_hint": (
            None
            if duck and parquet
            else 'pip install "autonomous-analytics-engineer[warehouse]"'
        ),
    }


def sanitize_table_name(raw_name: str) -> str:
    """Normalize a dataset filename or label into a safe SQL identifier."""
    stem = Path(raw_name).stem if "." in raw_name else raw_name
    cleaned = _SAFE_TABLE_NAME_RE.sub("_", stem).strip("_").lower()
    if not cleaned:
        return "dataset"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def load_parquet_rows(
    path: Path,
) -> tuple[tuple[str, ...], tuple[dict[str, Any], ...]]:
    """Read a Parquet file into (columns, rows) using optional pyarrow or duckdb."""
    if importlib.util.find_spec("pyarrow") is not None:
        import pyarrow.parquet as pq  # type: ignore[import-not-found]

        arrow_table = pq.read_table(str(path))
        columns = tuple(str(name) for name in arrow_table.column_names)
        rows = tuple(arrow_table.to_pylist())
        return columns, rows

    if is_duckdb_available():
        import duckdb  # type: ignore[import-not-found]

        conn = duckdb.connect(database=":memory:")
        try:
            conn.execute("SET autoinstall_known_extensions = false")
            conn.execute("SET autoload_known_extensions = false")
            rel = conn.execute("SELECT * FROM read_parquet(?)", [str(path)])
            columns = tuple(desc[0] for desc in (rel.description or ()))
            raw_rows = rel.fetchall()
            rows = tuple(dict(zip(columns, r, strict=False)) for r in raw_rows)
            return columns, rows
        finally:
            conn.close()

    raise WarehouseDependencyError(
        "Parquet support requires optional dependencies. Install with: "
        'pip install "autonomous-analytics-engineer[warehouse]"'
    )


def _row_to_tuple(row: Any, cols: list[str]) -> tuple[Any, ...]:
    if isinstance(row, dict):
        return tuple(row.get(c) for c in cols)
    return tuple(row)


def _sqlite_value(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, str, bytes)):
        return value
    if isinstance(value, bool):
        return int(value)
    return str(value)


def _infer_sqlite_type(values: list[Any]) -> str:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "TEXT"
    if all(isinstance(v, bool) or isinstance(v, int) for v in non_null):
        return "INTEGER"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
        return "REAL"
    return "TEXT"


class WarehouseSession:
    """In-memory multi-table SQL session isolated from filesystem and network."""

    def __init__(
        self,
        tables: dict[str, AnalyticsTable],
        *,
        prefer_duckdb: bool = True,
    ):
        self._tables: dict[str, AnalyticsTable] = {
            sanitize_table_name(name): table for name, table in tables.items()
        }
        use_duck = prefer_duckdb and is_duckdb_available()
        self._engine = "duckdb" if use_duck else "sqlite"

    @property
    def engine(self) -> str:
        return self._engine

    @property
    def table_names(self) -> tuple[str, ...]:
        return tuple(self._tables.keys())

    def query(
        self,
        sql: str,
        *,
        max_rows: int = 200,
        timeout_s: float = 10.0,
    ) -> WarehouseQueryResult:
        """Validate and run a single read-only SQL query across registered tables."""
        validated_sql = validate_read_only_sql(sql)
        safe_limit = max(1, min(int(max_rows), 1000))
        safe_timeout = float(timeout_s)
        if safe_timeout <= 0 or safe_timeout > 60.0:
            raise ValueError("timeout_s must be between 0 and 60 seconds.")
        if self._engine == "duckdb":
            return self._run_duckdb(validated_sql, safe_limit, safe_timeout)
        return self._run_sqlite(validated_sql, safe_limit, safe_timeout)

    def _run_duckdb(
        self, sql: str, max_rows: int, timeout_s: float
    ) -> WarehouseQueryResult:
        import duckdb  # type: ignore[import-not-found]
        import pandas as pd

        conn = duckdb.connect(database=":memory:")
        timed_out = threading.Event()

        def _interrupt() -> None:
            timed_out.set()
            try:
                conn.interrupt()
            except Exception:
                pass

        timer = threading.Timer(timeout_s, _interrupt)
        timer.daemon = True
        try:
            for name, table in self._tables.items():
                cols = list(table.columns)
                normalized = [_row_to_tuple(r, cols) for r in table.rows]
                frame = pd.DataFrame(normalized, columns=cols)
                conn.register(f"__src_{name}", frame)
                conn.execute(
                    f'CREATE TABLE "{name}" AS SELECT * FROM "__src_{name}"'
                )
                conn.unregister(f"__src_{name}")

            # Lock down filesystem, network, and extensions before running user SQL.
            conn.execute("SET autoinstall_known_extensions = false")
            conn.execute("SET autoload_known_extensions = false")
            try:
                conn.execute("SET allow_community_extensions = false")
            except Exception:
                pass
            conn.execute("SET enable_external_access = false")
            conn.execute("SET lock_configuration = true")

            timer.start()
            cursor = conn.execute(sql)
            columns = tuple(desc[0] for desc in (cursor.description or ()))
            fetched = cursor.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            slice_rows = fetched[:max_rows]
            rows = tuple(dict(zip(columns, row, strict=False)) for row in slice_rows)
            return WarehouseQueryResult(
                engine="duckdb",
                sql=sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
            )
        except Exception as exc:
            if timed_out.is_set():
                raise WarehouseTimeoutError(
                    f"Warehouse SQL query exceeded timeout of {timeout_s:.1f}s."
                ) from exc
            raise
        finally:
            timer.cancel()
            conn.close()

    def _run_sqlite(
        self, sql: str, max_rows: int, timeout_s: float
    ) -> WarehouseQueryResult:
        conn = sqlite3.connect(":memory:")
        deadline = time.monotonic() + timeout_s

        def _check_timeout() -> int:
            return 1 if time.monotonic() >= deadline else 0

        try:
            for name, table in self._tables.items():
                cols = list(table.columns)
                if not cols:
                    continue
                normalized = [_row_to_tuple(r, cols) for r in table.rows]
                col_defs = []
                for idx, col in enumerate(cols):
                    sample = [r[idx] for r in normalized[:100]]
                    col_defs.append(f'"{col}" {_infer_sqlite_type(sample)}')
                conn.execute(f'CREATE TABLE "{name}" ({", ".join(col_defs)})')
                if normalized:
                    placeholders = ", ".join("?" for _ in cols)
                    quoted_cols = ", ".join(f'"{c}"' for c in cols)
                    conn.executemany(
                        f'INSERT INTO "{name}" ({quoted_cols}) VALUES ({placeholders})',
                        [tuple(_sqlite_value(v) for v in r) for r in normalized],
                    )

            conn.set_progress_handler(_check_timeout, 1000)
            cursor = conn.execute(sql)
            columns = tuple(desc[0] for desc in (cursor.description or ()))
            fetched = cursor.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            slice_rows = fetched[:max_rows]
            rows = tuple(dict(zip(columns, row, strict=False)) for row in slice_rows)
            return WarehouseQueryResult(
                engine="sqlite",
                sql=sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
            )
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc).lower() or time.monotonic() >= deadline:
                raise WarehouseTimeoutError(
                    f"Warehouse SQL query exceeded timeout of {timeout_s:.1f}s."
                ) from exc
            raise
        finally:
            conn.set_progress_handler(None, 0)
            conn.close()
