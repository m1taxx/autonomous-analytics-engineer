"""Load declarative JSON table schemas into frozen AAE validation contracts."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, get_args

from aae.validation.models import ColumnRule, LogicalType, TableSchema

_VALID_LOGICAL_TYPES: frozenset[str] = frozenset(get_args(LogicalType))


def _parse_column_rule(raw: Any, index: int) -> ColumnRule:
    if not isinstance(raw, Mapping):
        raise ValueError(f"Column rule at index {index} must be a JSON object.")

    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f"Column rule at index {index} must have a non-empty string 'name'."
        )

    raw_dtype = raw.get("dtype")
    dtype: LogicalType | None
    if raw_dtype is None:
        dtype = None
    elif isinstance(raw_dtype, str) and raw_dtype in _VALID_LOGICAL_TYPES:
        dtype = raw_dtype  # type: ignore[assignment]
    else:
        allowed = ", ".join(sorted(_VALID_LOGICAL_TYPES))
        raise ValueError(
            f"Column '{name}' has invalid dtype {raw_dtype!r}. Expected one of: "
            f"{allowed}."
        )

    raw_allowed = raw.get("allowed_values")
    allowed_values: frozenset[Any] | None
    if raw_allowed is None:
        allowed_values = None
    elif isinstance(raw_allowed, list):
        allowed_values = frozenset(raw_allowed)
    else:
        raise ValueError(
            f"Column '{name}' field 'allowed_values' must be a list when provided."
        )

    min_value = raw.get("min_value")
    if min_value is not None and (
        isinstance(min_value, bool) or not isinstance(min_value, (int, float))
    ):
        raise ValueError(f"Column '{name}' field 'min_value' must be numeric.")

    max_value = raw.get("max_value")
    if max_value is not None and (
        isinstance(max_value, bool) or not isinstance(max_value, (int, float))
    ):
        raise ValueError(f"Column '{name}' field 'max_value' must be numeric.")

    return ColumnRule(
        name=name.strip(),
        dtype=dtype,
        required=bool(raw.get("required", True)),
        nullable=bool(raw.get("nullable", True)),
        min_value=float(min_value) if min_value is not None else None,
        max_value=float(max_value) if max_value is not None else None,
        allowed_values=allowed_values,
        unique=bool(raw.get("unique", False)),
    )


def schema_from_dict(payload: Mapping[str, Any]) -> TableSchema:
    """Parse a plain dictionary into an immutable TableSchema contract."""
    if not isinstance(payload, Mapping):
        raise ValueError("Schema definition must be a JSON object.")

    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Schema must define a non-empty string 'name'.")

    raw_columns = payload.get("columns")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ValueError("Schema must define a non-empty list 'columns'.")

    columns = tuple(
        _parse_column_rule(item, idx) for idx, item in enumerate(raw_columns)
    )
    return TableSchema(
        name=name.strip(),
        columns=columns,
        strict_columns=bool(payload.get("strict_columns", False)),
    )


def load_table_schema(path: str | Path) -> TableSchema:
    """Load a declarative UTF-8 JSON schema file into an immutable TableSchema."""
    schema_path = Path(path)
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")

    try:
        data = json.loads(schema_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in schema file '{schema_path}': {exc}") from exc

    return schema_from_dict(data)
