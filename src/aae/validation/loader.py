"""Load declarative JSON table schemas into frozen AAE validation contracts."""

import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any, get_args

from aae.validation.models import ColumnRule, LogicalType, TableSchema

_VALID_LOGICAL_TYPES: frozenset[str] = frozenset(get_args(LogicalType))
_COLUMN_KEYS = frozenset({
    "name", "dtype", "allowed_values", "min_value", "max_value",
    "required", "nullable", "unique",
})


def _strict_bool(raw: Mapping[str, Any], key: str, default: bool, context: str) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{context} field '{key}' must be a boolean.")
    return value


def _parse_column_rule(raw: Any, index: int) -> ColumnRule:
    if not isinstance(raw, Mapping):
        raise ValueError(f"Column rule at index {index} must be a JSON object.")

    unknown = set(raw) - _COLUMN_KEYS
    if unknown:
        raise ValueError(
            f"Column rule at index {index} has unknown field(s): "
            f"{', '.join(sorted(str(key) for key in unknown))}."
        )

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
        try:
            allowed_values = frozenset(raw_allowed)
        except TypeError as exc:
            raise ValueError(
                f"Column '{name}' field 'allowed_values' must contain hashable values."
            ) from exc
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

    for field_name, value in (("min_value", min_value), ("max_value", max_value)):
        if value is not None and not math.isfinite(value):
            raise ValueError(f"Column '{name}' field '{field_name}' must be finite.")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise ValueError(
            f"Column '{name}' field 'min_value' cannot exceed 'max_value'."
        )

    return ColumnRule(
        name=name.strip(),
        dtype=dtype,
        required=_strict_bool(raw, "required", True, f"Column '{name}'"),
        nullable=_strict_bool(raw, "nullable", True, f"Column '{name}'"),
        min_value=float(min_value) if min_value is not None else None,
        max_value=float(max_value) if max_value is not None else None,
        allowed_values=allowed_values,
        unique=_strict_bool(raw, "unique", False, f"Column '{name}'"),
    )


def schema_from_dict(payload: Mapping[str, Any]) -> TableSchema:
    """Parse a plain dictionary into an immutable TableSchema contract."""
    if not isinstance(payload, Mapping):
        raise ValueError("Schema definition must be a JSON object.")

    unknown = set(payload) - {"name", "columns", "strict_columns"}
    if unknown:
        raise ValueError(
            "Schema has unknown field(s): "
            f"{', '.join(sorted(str(key) for key in unknown))}."
        )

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
        strict_columns=_strict_bool(payload, "strict_columns", False, "Schema"),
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
