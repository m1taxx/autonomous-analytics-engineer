# Design

## Architectural Approach

Keep the implementation minimal inside `src/aae/data/` following the Modular Monolith and no-premature-abstraction principles:

- `src/aae/data/models.py` — plain Python `@dataclass` structures (`DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`). No Pandas imports in this module.
- `src/aae/data/profiler.py` — private Pandas helpers (`_load_csv`, `_profile_column`, `_detect_quality_issues`) and the single public entry point `profile_csv(path: str | Path) -> DatasetProfile`.
- `src/aae/data/__init__.py` — re-export `profile_csv` and the public dataclasses.

## Data Contracts

```python
@dataclass(frozen=True)
class DatasetInfo:
    rows: int
    columns: int
    source_name: str

@dataclass(frozen=True)
class NumericStats:
    min: float | None
    max: float | None
    mean: float | None
    median: float | None
    std: float | None

@dataclass(frozen=True)
class ColumnProfile:
    name: str
    dtype: str
    missing_count: int
    missing_ratio: float
    unique_count: int
    numeric_stats: NumericStats | None = None

@dataclass(frozen=True)
class QualityIssue:
    code: str
    severity: Literal["info", "warning", "error"]
    message: str
    column: str | None = None

@dataclass(frozen=True)
class DatasetProfile:
    info: DatasetInfo
    columns: list[ColumnProfile]
    duplicate_rows: int
    issues: list[QualityIssue]
```

## Key Decisions

1. **Single public entry point (`profile_csv`)**: Keeps `pd.DataFrame` completely encapsulated inside `aae/data/profiler.py`. Later, when `profile_dataframe` or Polars support is genuinely needed, it can be added without breaking callers.
2. **No duplicated schema in `DatasetInfo`**: Column names and dtypes live solely in `DatasetProfile.columns` (`ColumnProfile`).
3. **Explicit `encoding="utf-8"` and `pathlib.Path`**: Ensures identical behavior across Windows and macOS.
4. **Empty file handling**: Catch `pandas.errors.EmptyDataError` inside `_load_csv` and return an empty `pd.DataFrame()` so `profile_csv` produces a valid `DatasetProfile` with `rows=0, columns=0` and an `empty_dataset` issue.
5. **Boolean exclusion**: Check `pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)` before computing `NumericStats`. Convert NumPy scalars to native Python `float` so results serialize cleanly.
6. **High missing rate threshold**: Constant `HIGH_MISSING_RATE_THRESHOLD = 0.2` (20%) defined at module level.
7. **Frozen dataclasses**: Immutable result objects prevent accidental downstream mutation.

## Non-Goals

- Abstract `DataEngine` base class or plugin registry.
- Reading Excel, Parquet, SQL, or REST APIs.
- AI-generated explanations, CLI wrapper, or FastAPI endpoint.
- Automatic data cleaning or mutation.
