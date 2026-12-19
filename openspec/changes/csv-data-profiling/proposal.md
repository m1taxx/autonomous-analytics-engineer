# Proposal

## Why

Autonomous Analytics Engineer (AAE) needs a working, deterministic end-to-end MVP before introducing AI orchestration, APIs, or external integrations. Right now the repository only contains a package scaffold with no analytical capability. Implementing CSV Data Profiling establishes the core foundation where Python performs all calculations reliably and returns structured results ready for downstream reporting or LLM interpretation.

## What Changes

- Add deterministic CSV dataset profiling to inspect schema, dimensions, missing values, uniqueness, duplicate rows, numeric summary statistics, and basic data quality issues.
- Expose a single public entry point returning plain Python structured data (`@dataclass`) so no DataFrame objects leak outside the data layer.
- Add comprehensive unit tests covering normal datasets, edge cases, and invalid inputs.
- Add a minimal runnable example demonstrating profiling on a sample CSV file.
- Update `README.md` to reflect the implemented MVP status accurately.

**Out of scope for this change:** Excel/XLSX support, databases, REST APIs, FastAPI, LangGraph, LLM Gateway, Polars, dbt, Dagster, visualizations, and MCP.

## Capabilities

### New Capabilities
- `data-profiling`: Deterministic profiling of tabular CSV datasets, including structure summary, per-column metrics, numeric statistics, duplicate detection, and rule-based quality issue reporting.

### Modified Capabilities
None.

## Impact

- New code under `src/aae/data/` (models and profiling logic) and exported public entry point from `src/aae/data/__init__.py`.
- New unit tests under `tests/unit/`.
- New usage example under `examples/`.
- Documentation update in `README.md`.
- No new third-party dependencies required (`pandas>=3.1`, `pytest>=8.0`, and `ruff>=0.6` are already configured).
