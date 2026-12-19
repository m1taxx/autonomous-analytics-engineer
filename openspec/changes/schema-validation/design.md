## Context

AAE's data, SQL, and analytics layers already converge on immutable `AnalyticsTable`. While `pandera 0.37.1` supports `pandas >= 3` and `pydantic-core 2.50.5` ships `cp315` wheels, `pandera` classifiers stop at Python 3.14. A small pure-stdlib validator gives immediate contract checks for CSV, XLSX, and SQL inputs with zero wheel risk and clean separation for an optional Pandera backend later.

## Goals / Non-Goals

**Goals:**
- Validate `AnalyticsTable` directly using frozen `@dataclass` rules and reports.
- Distinguish `bool` from `int` (since `isinstance(True, int)` in Python).
- Keep violation examples bounded (`max_examples=5` by default) so reports stay concise and safe.

**Non-Goals:**
- Do not install `pandera` or modify `pyproject.toml` in this change.
- Do not wire schema files into CLI flags yet.

## Decisions

### 1. Logical type checking
- `"int"`: `int` and not `bool`.
- `"float"`: `int` or `float` (not `bool`, not `NaN`).
- `"bool"`: `bool` (or strict integer `0`/`1` only if needed — keep strict `isinstance(v, bool)` for clarity).
- `"str"`: `isinstance(v, str)`.
- `"date"`: `date` / `datetime` or valid ISO date string (`date.fromisoformat`).
