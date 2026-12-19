"""Plain Python models and exceptions for the read-only SQL engine."""

from dataclasses import dataclass
from typing import Any


class SQLValidationError(ValueError):
    """Raised when a SQL statement violates read-only safety rules."""


@dataclass(frozen=True)
class QueryResult:
    """Immutable result returned by read-only SQL execution."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    row_count: int
    truncated: bool
    execution_ms: float
    dialect: str
