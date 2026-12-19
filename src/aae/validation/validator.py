"""Deterministic zero-dependency schema validator over AnalyticsTable."""

import math
from collections import Counter
from datetime import date, datetime
from typing import Any

from aae.analytics.models import AnalyticsTable
from aae.validation.models import (
    ColumnRule,
    LogicalType,
    SchemaValidationReport,
    TableSchema,
    ValidationViolation,
)


def _matches_type(value: Any, dtype: LogicalType) -> bool:
    if dtype == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if dtype == "float":
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return not math.isnan(float(value))
        return False
    if dtype == "bool":
        return isinstance(value, bool)
    if dtype == "str":
        return isinstance(value, str)
    if dtype == "date":
        if isinstance(value, (date, datetime)):
            return True
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return False
            try:
                if "T" in text:
                    datetime.fromisoformat(text.replace("Z", "+00:00"))
                else:
                    date.fromisoformat(text)
                return True
            except ValueError:
                return False
        return False
    return False


def _add_example(examples: list[Any], value: Any, max_examples: int) -> None:
    if len(examples) < max_examples:
        examples.append(value)


def _validate_column(
    table: AnalyticsTable,
    col_idx: int,
    rule: ColumnRule,
    max_examples: int,
) -> list[ValidationViolation]:
    violations: list[ValidationViolation] = []
    null_count = 0
    type_count = 0
    type_examples: list[Any] = []
    range_count = 0
    range_examples: list[Any] = []
    allowed_count = 0
    allowed_examples: list[Any] = []
    seen_values: Counter[Any] = Counter()

    for row in table.rows:
        value = row[col_idx]
        if value is None:
            null_count += 1
            continue

        if rule.dtype is not None and not _matches_type(value, rule.dtype):
            type_count += 1
            _add_example(type_examples, value, max_examples)
            continue

        if (rule.min_value is not None or rule.max_value is not None) and (
            isinstance(value, (int, float)) and not isinstance(value, bool)
        ):
            num = float(value)
            below = rule.min_value is not None and num < rule.min_value
            above = rule.max_value is not None and num > rule.max_value
            if below or above:
                range_count += 1
                _add_example(range_examples, value, max_examples)

        if rule.allowed_values is not None and value not in rule.allowed_values:
            allowed_count += 1
            _add_example(allowed_examples, value, max_examples)

        if rule.unique:
            seen_values[value] += 1

    if not rule.nullable and null_count > 0:
        violations.append(
            ValidationViolation(
                code="null_values",
                column=rule.name,
                count=null_count,
                message=(
                    f"Column '{rule.name}' has {null_count} null value(s) "
                    "but is non-nullable."
                ),
            )
        )
    if type_count > 0:
        violations.append(
            ValidationViolation(
                code="invalid_type",
                column=rule.name,
                count=type_count,
                message=(
                    f"Column '{rule.name}' has {type_count} value(s) not matching "
                    f"type '{rule.dtype}'."
                ),
                examples=tuple(type_examples),
            )
        )
    if range_count > 0:
        violations.append(
            ValidationViolation(
                code="out_of_range",
                column=rule.name,
                count=range_count,
                message=(
                    f"Column '{rule.name}' has {range_count} value(s) outside "
                    f"[{rule.min_value}, {rule.max_value}]."
                ),
                examples=tuple(range_examples),
            )
        )
    if allowed_count > 0:
        violations.append(
            ValidationViolation(
                code="disallowed_value",
                column=rule.name,
                count=allowed_count,
                message=(
                    f"Column '{rule.name}' has {allowed_count} value(s) outside "
                    "allowed_values."
                ),
                examples=tuple(allowed_examples),
            )
        )
    if rule.unique:
        duplicates = [val for val, cnt in seen_values.items() if cnt > 1]
        if duplicates:
            dup_count = sum(seen_values[val] - 1 for val in duplicates)
            violations.append(
                ValidationViolation(
                    code="duplicate_values",
                    column=rule.name,
                    count=dup_count,
                    message=(
                        f"Column '{rule.name}' has {dup_count} duplicate "
                        "non-null value(s)."
                    ),
                    examples=tuple(duplicates[:max_examples]),
                )
            )

    return violations


def validate_table_schema(
    table: AnalyticsTable,
    schema: TableSchema,
    *,
    max_examples: int = 5,
) -> SchemaValidationReport:
    """Validate an immutable AnalyticsTable against a declarative TableSchema."""
    if max_examples < 0:
        raise ValueError("max_examples must be non-negative.")

    index_map = {col: idx for idx, col in enumerate(table.columns)}
    rule_names = {rule.name for rule in schema.columns}
    violations: list[ValidationViolation] = []

    if schema.strict_columns:
        extra = [col for col in table.columns if col not in rule_names]
        for col in extra:
            violations.append(
                ValidationViolation(
                    code="unexpected_column",
                    column=col,
                    count=1,
                    message=f"Unexpected column '{col}' not declared in schema.",
                )
            )

    for rule in schema.columns:
        if rule.name not in index_map:
            if rule.required:
                violations.append(
                    ValidationViolation(
                        code="missing_column",
                        column=rule.name,
                        count=1,
                        message=f"Required column '{rule.name}' is missing.",
                    )
                )
            continue
        violations.extend(
            _validate_column(table, index_map[rule.name], rule, max_examples)
        )

    return SchemaValidationReport(
        schema_name=schema.name,
        source_name=table.source_name,
        row_count=len(table.rows),
        is_valid=(len(violations) == 0),
        violations=tuple(violations),
    )
