# Tasks

## 1. Data Models
- [x] Create `src/aae/data/models.py` with frozen dataclasses: `DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`.

## 2. CSV Loader and Profiler
- [x] Create `src/aae/data/profiler.py` with:
  - `_load_csv(path: Path) -> pd.DataFrame` (UTF-8, `FileNotFoundError`, `UnicodeDecodeError`, `EmptyDataError` handling).
  - `_profile_column(series: pd.Series) -> ColumnProfile` (missing count/ratio, unique count, `NumericStats` excluding `bool` and all-null columns, native Python `float` conversion).
  - `_detect_quality_issues(info: DatasetInfo, columns: list[ColumnProfile], duplicate_rows: int) -> list[QualityIssue]`.
  - `profile_csv(path: str | Path) -> DatasetProfile`.
- [x] Re-export `profile_csv` and public dataclasses in `src/aae/data/__init__.py`.

## 3. Testing
- [x] Create `tests/unit/test_profiler.py` covering:
  - Normal CSV profiling (counts, dtypes, numeric stats, duplicates).
  - Missing file path (`FileNotFoundError`).
  - Invalid UTF-8 file (`UnicodeDecodeError`).
  - Empty CSV (0 bytes) and headers-only CSV (0 rows) producing `empty_dataset` issue without division by zero.
  - Column with all `NaN` values (`numeric_stats is None`).
  - Single non-null numeric value (`std is None`).
  - Boolean column (`numeric_stats is None`).
  - Quality issue rules: `missing_values`, `high_missing_rate` (> 20%, not duplicated as `missing_values`), `constant_column`, `duplicate_rows`.
  - Output contains only plain Python types and `@dataclass` instances (no `pd.DataFrame` or NumPy scalars).
- [x] Run `.venv\Scripts\pytest.exe` and verify all tests pass.
- [x] Run `.venv\Scripts\ruff.exe check .` and verify zero issues.

## 4. Example and Docs
- [x] Create `examples/profile_sample_csv.py` demonstrating `profile_csv()` on a temporary or inline sample dataset.
- [x] Update `README.md` to document the implemented CSV Data Profiling MVP and how to run tests.
