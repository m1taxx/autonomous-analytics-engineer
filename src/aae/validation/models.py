"""Frozen Python dataclass contracts for deterministic schema validation."""

from dataclasses import dataclass
from typing import Any, Literal

LogicalType = Literal["int", "float", "str", "bool", "date"]


@dataclass(frozen=True)
class ColumnRule:
    """Validation rules for a single logical column."""

    name: str
    dtype: LogicalType | None = None
    required: bool = True
    nullable: bool = True
    min_value: float | None = None
    max_value: float | None = None
    allowed_values: frozenset[Any] | None = None
    unique: bool = False


@dataclass(frozen=True)
class TableSchema:
    """Schema contract validated against an immutable AnalyticsTable."""

    name: str
    columns: tuple[ColumnRule, ...]
    strict_columns: bool = False


@dataclass(frozen=True)
class ValidationViolation:
    """Structured violation emitted when a table breaches a schema rule."""

    code: str
    message: str
    column: str | None = None
    count: int = 1
    examples: tuple[Any, ...] = ()


@dataclass(frozen=True)
class SchemaValidationReport:
    """Immutable result of validating an AnalyticsTable against a TableSchema."""

    schema_name: str
    source_name: str
    row_count: int
    is_valid: bool
    violations: tuple[ValidationViolation, ...]
