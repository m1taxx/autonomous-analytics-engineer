"""Input adapters normalizing SQL, file, and mapping data into AnalyticsTable."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aae.analytics.models import AnalyticsTable
from aae.sql.models import QueryResult


def table_from_query_result(
    result: QueryResult,
    *,
    source_name: str | None = None,
) -> AnalyticsTable:
    """Convert an immutable SQL QueryResult into an AnalyticsTable."""
    name = source_name or f"sql:{result.dialect}"
    return AnalyticsTable(
        columns=tuple(result.columns),
        rows=tuple(tuple(row) for row in result.rows),
        source_name=name,
    )


def table_from_mappings(
    rows: Sequence[Mapping[str, Any]],
    *,
    columns: Sequence[str] | None = None,
    source_name: str = "mappings",
) -> AnalyticsTable:
    """Convert plain row mappings into an immutable AnalyticsTable."""
    if columns is not None:
        col_tuple = tuple(columns)
    elif rows:
        seen: list[str] = []
        for row in rows:
            for key in row:
                if key not in seen:
                    seen.append(str(key))
        col_tuple = tuple(seen)
    else:
        col_tuple = ()

    normalized_rows = tuple(tuple(row.get(col) for col in col_tuple) for row in rows)
    return AnalyticsTable(
        columns=col_tuple,
        rows=normalized_rows,
        source_name=source_name,
    )


def load_analytics_table(
    path: str | Path,
    *,
    sheet_name: str | int | None = None,
) -> AnalyticsTable:
    """Load a local CSV or XLSX file into an immutable AnalyticsTable.

    Pandas stays strictly local to this function so no DataFrame leaks outside.
    """
    import pandas as pd

    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Input file not found: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(file_path, encoding="utf-8")
        source_name = file_path.name
    elif suffix == ".xlsx":
        target_sheet: str | int = 0 if sheet_name is None else sheet_name
        df = pd.read_excel(file_path, sheet_name=target_sheet, engine="openpyxl")
        source_name = f"{file_path.name}#{target_sheet}"
    else:
        raise ValueError(
            f"Unsupported file format '{suffix}'. Expected '.csv' or '.xlsx'."
        )

    columns = tuple(str(col) for col in df.columns)
    rows = tuple(
        tuple(
            None if pd.isna(val) else val.item() if hasattr(val, "item") else val
            for val in row
        )
        for row in df.itertuples(index=False, name=None)
    )
    return AnalyticsTable(columns=columns, rows=rows, source_name=source_name)


def require_columns(table: AnalyticsTable, required: Sequence[str]) -> dict[str, int]:
    """Validate required columns exist and return their positional index mapping."""
    index_map = {col: idx for idx, col in enumerate(table.columns)}
    missing = [col for col in required if col not in index_map]
    if missing:
        missing_str = ", ".join(missing)
        raise ValueError(
            f"Missing required column(s) in '{table.source_name}': {missing_str}"
        )
    return index_map
