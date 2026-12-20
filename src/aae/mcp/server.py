"""Strictly scoped stdio MCP server exposing AAE's deterministic core."""

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from mcp.server import MCPServer

from aae import __version__
from aae.analytics import (
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
)
from aae.data import profile_csv, profile_excel
from aae.reporting import (
    ab_report_to_dict,
    profile_to_dict,
    query_result_to_dict,
    retention_to_dict,
    validation_report_to_dict,
)
from aae.sql import SQLiteReadOnlyEngine
from aae.validation import schema_from_dict, validate_table_schema

DATA_EXTENSIONS: frozenset[str] = frozenset({".csv", ".xlsx"})
DB_EXTENSIONS: frozenset[str] = frozenset({".db", ".sqlite", ".sqlite3"})
DEFAULT_MAX_FILE_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_SQL_ROWS = 500
DEFAULT_SQL_TIMEOUT_S = 10.0
DEFAULT_MAX_RESPONSE_BYTES = 1_048_576
DEFAULT_MAX_TABLE_ROWS = 200_000
DEFAULT_MAX_SQL_LENGTH = 20_000


def _validate_positive_int(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")


def _strict_json_safe(value: Any) -> Any:
    """Recursively convert values to strict JSON-compatible plain Python types."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "0x" + bytes(value).hex()
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _strict_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_strict_json_safe(item) for item in value]
    if hasattr(value, "tolist"):
        return _strict_json_safe(value.tolist())
    if hasattr(value, "item"):
        return _strict_json_safe(value.item())
    return str(value)


def _enforce_response_size(
    payload: dict[str, Any],
    *,
    max_response_bytes: int,
    tool_name: str,
) -> dict[str, Any]:
    """Ensure compact UTF-8 JSON payload stays within ``max_response_bytes``."""
    encoded_size = len(
        json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    )
    if encoded_size > max_response_bytes:
        raise ValueError(
            f"Tool '{tool_name}' response exceeds maximum allowed size "
            f"({encoded_size} > {max_response_bytes} bytes). Narrow the query, "
            "reduce max_rows, or request fewer columns/cohorts."
        )
    return payload


def _enforce_table_row_limit(
    table: Any,
    *,
    max_table_rows: int,
    tool_name: str,
) -> None:
    """Reject in-memory analytics tables exceeding ``max_table_rows``."""
    row_count = len(table.rows)
    if row_count > max_table_rows:
        raise ValueError(
            f"Tool '{tool_name}' dataset exceeds maximum allowed rows "
            f"({row_count} > {max_table_rows})."
        )


def resolve_allowed_path(
    raw_path: str | Path,
    allowed_roots: Sequence[str | Path],
    *,
    allowed_extensions: frozenset[str] = DATA_EXTENSIONS,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> Path:
    """Resolve and validate a file path strictly inside allowed_roots.

    Blocks empty allowed_roots (deny-by-default), relative traversal ('..'),
    symlinks/Windows junctions escaping allowed roots, disallowed extensions,
    missing files, directories, and oversized files.
    """
    if not allowed_roots:
        raise PermissionError(
            "Access denied: allowed_roots must contain at least one directory."
        )
    if not isinstance(raw_path, (str, Path)) or not str(raw_path).strip():
        raise ValueError("File path must be a non-empty string.")
    _validate_positive_int(max_file_bytes, "max_file_bytes")

    canonical_roots: list[Path] = []
    for root in allowed_roots:
        root_path = Path(root).resolve(strict=False)
        if root_path.exists() and root_path.is_dir():
            canonical_roots.append(root_path)

    if not canonical_roots:
        raise PermissionError(
            "Access denied: no existing directory in allowed_roots."
        )

    candidate = Path(raw_path)
    if not candidate.exists():
        raise FileNotFoundError(f"File not found: {candidate}")

    # strict=True resolves symlinks and Windows junctions to their real target.
    resolved = candidate.resolve(strict=True)
    if not any(resolved.is_relative_to(root) for root in canonical_roots):
        raise PermissionError(
            f"Access denied: '{candidate}' resolves outside allowed_roots."
        )
    if not resolved.is_file():
        raise ValueError(f"Path must point to a regular file: {candidate}")

    suffix = resolved.suffix.lower()
    if suffix not in allowed_extensions:
        allowed = ", ".join(sorted(allowed_extensions))
        raise ValueError(
            f"Unsupported file extension '{suffix}'. Allowed: {allowed}."
        )

    size_bytes = resolved.stat().st_size
    if size_bytes > max_file_bytes:
        raise ValueError(
            f"File exceeds maximum allowed size ({size_bytes} > {max_file_bytes})."
        )
    return resolved


def create_mcp_server(
    allowed_roots: Sequence[str | Path] = (),
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_sql_rows: int = DEFAULT_MAX_SQL_ROWS,
    sql_timeout_s: float = DEFAULT_SQL_TIMEOUT_S,
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    max_table_rows: int = DEFAULT_MAX_TABLE_ROWS,
    max_sql_length: int = DEFAULT_MAX_SQL_LENGTH,
) -> MCPServer:
    """Create a stdio MCP server exposing 5 deterministic read-only AAE tools."""
    _validate_positive_int(max_file_bytes, "max_file_bytes")
    _validate_positive_int(max_sql_rows, "max_sql_rows")
    _validate_positive_int(max_response_bytes, "max_response_bytes")
    _validate_positive_int(max_table_rows, "max_table_rows")
    _validate_positive_int(max_sql_length, "max_sql_length")
    if (
        isinstance(sql_timeout_s, bool)
        or not isinstance(sql_timeout_s, (int, float))
        or not math.isfinite(sql_timeout_s)
        or sql_timeout_s <= 0
    ):
        raise ValueError("sql_timeout_s must be a finite positive number.")

    roots = tuple(allowed_roots)
    server = MCPServer(
        name="autonomous-analytics-engineer",
        version=__version__,
        instructions=(
            "Deterministic read-only analytics tools. "
            "No automatic LLM calls or database mutations are performed."
        ),
    )

    @server.tool()
    def profile_dataset(
        path: str,
        sheet: str | int | None = None,
    ) -> dict[str, Any]:
        """Deterministically profile a CSV or XLSX dataset inside allowed_roots."""
        resolved = resolve_allowed_path(
            path,
            roots,
            allowed_extensions=DATA_EXTENSIONS,
            max_file_bytes=max_file_bytes,
        )
        if resolved.suffix.lower() == ".xlsx":
            profile = profile_excel(resolved, sheet_name=sheet)
        else:
            profile = profile_csv(resolved)
        payload = _strict_json_safe(profile_to_dict(profile))
        return _enforce_response_size(
            payload,
            max_response_bytes=max_response_bytes,
            tool_name="profile_dataset",
        )

    @server.tool()
    def validate_dataset(
        path: str,
        schema_dict: dict[str, Any],
        sheet: str | int | None = None,
    ) -> dict[str, Any]:
        """Validate a CSV or XLSX dataset against a JSON schema contract."""
        resolved = resolve_allowed_path(
            path,
            roots,
            allowed_extensions=DATA_EXTENSIONS,
            max_file_bytes=max_file_bytes,
        )
        schema = schema_from_dict(schema_dict)
        table = load_analytics_table(resolved, sheet_name=sheet)
        _enforce_table_row_limit(
            table,
            max_table_rows=max_table_rows,
            tool_name="validate_dataset",
        )
        report = validate_table_schema(table, schema)
        payload = _strict_json_safe(validation_report_to_dict(report))
        return _enforce_response_size(
            payload,
            max_response_bytes=max_response_bytes,
            tool_name="validate_dataset",
        )

    @server.tool()
    def evaluate_ab(
        path: str,
        group_column: str,
        control_group: str,
        treatment_group: str,
        proportion_metrics: list[str] | None = None,
        continuous_metrics: list[str] | None = None,
        expected_ratio: list[float] | None = None,
        alpha: float = 0.05,
        correction_method: str = "holm",
        sheet: str | int | None = None,
    ) -> dict[str, Any]:
        """Run deterministic SRM, proportion z-tests, and Mann-Whitney U tests."""
        resolved = resolve_allowed_path(
            path,
            roots,
            allowed_extensions=DATA_EXTENSIONS,
            max_file_bytes=max_file_bytes,
        )
        table = load_analytics_table(resolved, sheet_name=sheet)
        _enforce_table_row_limit(
            table,
            max_table_rows=max_table_rows,
            tool_name="evaluate_ab",
        )
        report = evaluate_ab_experiment(
            table,
            group_column=group_column,
            control_group=control_group,
            treatment_group=treatment_group,
            proportion_metrics=tuple(proportion_metrics or ()),
            continuous_metrics=tuple(continuous_metrics or ()),
            expected_ratio=tuple(expected_ratio) if expected_ratio else None,
            alpha=alpha,
            correction_method=correction_method,  # type: ignore[arg-type]
        )
        payload = _strict_json_safe(ab_report_to_dict(report))
        return _enforce_response_size(
            payload,
            max_response_bytes=max_response_bytes,
            tool_name="evaluate_ab",
        )

    @server.tool()
    def compute_retention(
        path: str,
        flag_columns: dict[str, str] | list[str],
        cohort_column: str | None = None,
        sheet: str | int | None = None,
    ) -> dict[str, Any]:
        """Compute deterministic overall and per-cohort retention from flag columns."""
        resolved = resolve_allowed_path(
            path,
            roots,
            allowed_extensions=DATA_EXTENSIONS,
            max_file_bytes=max_file_bytes,
        )
        table = load_analytics_table(resolved, sheet_name=sheet)
        _enforce_table_row_limit(
            table,
            max_table_rows=max_table_rows,
            tool_name="compute_retention",
        )
        report = compute_retention_from_flags(
            table,
            flag_columns,
            cohort_column=cohort_column,
        )
        payload = _strict_json_safe(retention_to_dict(report))
        return _enforce_response_size(
            payload,
            max_response_bytes=max_response_bytes,
            tool_name="compute_retention",
        )

    @server.tool()
    def query_sqlite_readonly(
        db_path: str,
        sql: str,
        max_rows: int = 100,
    ) -> dict[str, Any]:
        """Execute a strictly read-only SQLite query inside allowed_roots."""
        if (
            isinstance(max_rows, bool)
            or not isinstance(max_rows, int)
            or max_rows <= 0
            or max_rows > max_sql_rows
        ):
            raise ValueError(
                f"max_rows must be an integer between 1 and {max_sql_rows}."
            )
        if not isinstance(sql, str) or len(sql) > max_sql_length:
            raise ValueError(
                f"SQL query length exceeds maximum allowed limit ({max_sql_length})."
            )
        resolved = resolve_allowed_path(
            db_path,
            roots,
            allowed_extensions=DB_EXTENSIONS,
            max_file_bytes=max_file_bytes,
        )
        engine = SQLiteReadOnlyEngine.from_file(resolved)
        try:
            result = engine.execute(
                sql,
                max_rows=max_rows,
                timeout_s=sql_timeout_s,
            )
        finally:
            engine.close()
        payload = _strict_json_safe(query_result_to_dict(result))
        return _enforce_response_size(
            payload,
            max_response_bytes=max_response_bytes,
            tool_name="query_sqlite_readonly",
        )

    return server
