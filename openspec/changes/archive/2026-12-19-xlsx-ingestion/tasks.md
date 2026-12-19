# Tasks

## 1. Dependency and Data Layer
- [x] Add `openpyxl>=3.1.5` to `dependencies` in `pyproject.toml` and install inside `.venv` (confirming pure-Python wheel install without compilation on Python 3.15.2).
- [x] Extract private `_profile_dataframe(df: pd.DataFrame, source_name: str) -> DatasetProfile` in `src/aae/data/profiler.py`.
- [x] Implement `_load_excel(...)` (`read_only=True, data_only=True`, explicit file/sheet errors, clean closing) and public `profile_excel(path: str | Path, *, sheet_name: str | int = 0) -> DatasetProfile`.
- [x] Export `profile_excel` in `src/aae/data/__init__.py`.

## 2. CLI Integration
- [x] Add optional `--sheet` argument in `src/aae/cli.py` and route `.xlsx` paths to `profile_excel`, catching `ValueError` for invalid sheet names with non-zero exit code.

## 3. Testing and Verification
- [x] Create `tests/unit/test_excel_profiler.py` covering:
  - Default first sheet (`sheet_name=0`) and explicit named sheet (`sheet_name="Sales"`).
  - Missing file (`FileNotFoundError`).
  - Missing sheet name (`ValueError` mentioning available sheets).
  - Completely empty sheet and header-only sheet (`empty_dataset` warning).
  - Sheet with formula cell (reads cached value or `None` without crashing).
  - CLI `aae profile workbook.xlsx --sheet Sales --format json`.
- [x] Run `.venv\Scripts\ruff.exe check .` and `.venv\Scripts\pytest.exe`.
