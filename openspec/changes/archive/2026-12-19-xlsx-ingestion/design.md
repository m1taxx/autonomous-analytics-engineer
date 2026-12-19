# Design

## Architectural Approach

Reuse the exact existing profiling pipeline by extracting one small private helper `_profile_dataframe(df: pd.DataFrame, source_name: str) -> DatasetProfile` inside `src/aae/data/profiler.py`. Keep `models.py`, `reporting/`, and `llm/` untouched.

- Dependency: add `openpyxl>=3.1.5` (`py2.py3-none-any.whl`, pure Python, no build step required on Python 3.15.2 / Windows / macOS).
- `src/aae/data/profiler.py`:
  - `_profile_dataframe(df: pd.DataFrame, source_name: str) -> DatasetProfile` — shared internal core used by both `profile_csv` and `profile_excel`.
  - `_load_excel(path: Path, sheet_name: str | int) -> tuple[pd.DataFrame, str]` — validates file existence, opens workbook with `openpyxl.load_workbook(path, read_only=True, data_only=True)` inside a `with`/closing block, validates `sheet_name` (raising `ValueError` with available sheet names if missing), converts rows into a `pd.DataFrame`, and returns `(df, resolved_sheet_name)`.
  - `profile_excel(path: str | Path, *, sheet_name: str | int = 0) -> DatasetProfile` — calls `_load_excel` and `_profile_dataframe` with `source_name=f"{excel_path.name}:{resolved_sheet}"`.
- `src/aae/data/__init__.py`: export `profile_excel`.
- `src/aae/cli.py`: add optional `--sheet` option; if `Path(args.path).suffix.lower() == ".xlsx"`, call `profile_excel(args.path, sheet_name=sheet_arg)` (converting digit-only strings to `int` only if not matching an exact sheet name, or passing string/0 directly).

## Key Decisions

1. **Use `read_only=True, data_only=True` in `openpyxl`:** keeps memory usage low on large sheets and reads cached formula values safely without running formulas.
2. **No changes to `DatasetInfo`:** encode the resolved sheet name cleanly as `f"{excel_path.name}:{resolved_sheet}"` inside `source_name` so `models.py`, `reporting/`, and `llm/` stay 100% backward-compatible.
3. **Always close workbook handles:** important on Windows so files aren't locked after profiling.

## Non-Goals

- Supporting `.xls` (legacy binary Excel format).
- Formula evaluation or merged-cell heuristics.
- Multi-sheet profiling in one call.
