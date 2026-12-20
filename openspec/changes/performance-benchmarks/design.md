# Design: Performance Benchmarks

## Scope & Constraints
- Zero changes to `frontend/`, `src/aae/`, or existing API/CLI contracts.
- Uses only Python standard library (`argparse`, `csv`, `gc`, `platform`, `random`, `tempfile`, `time`, `tracemalloc`) plus AAE's existing public modules (`profile_csv`, `load_analytics_table`, `validate_table_schema`, `evaluate_ab_experiment`, `compute_retention_from_flags`).
- Temporary synthetic CSV files are created in a temporary directory and cleaned up automatically so no large CSV artifacts are committed.

## Dataset Schema
Five columns mirroring AAE's typical product analytics / A/B test workload:
- `user_id` (`int`, unique, non-null)
- `version` (`str`: `"control"` / `"treatment"`, ~50/50)
- `retention_1` (`int`: `0` / `1`)
- `retention_7` (`int`: `0` / `1`)
- `score` (`float`, ~2% missing, non-negative with mild skew)

## Measurements
For each row count (`100_000`, `1_000_000`) and each stage:
- Wall-clock time (`time.perf_counter()` in seconds)
- Peak Python memory allocation (`tracemalloc.get_traced_memory()` in MiB, isolated per stage with `gc.collect()` before each measurement).
- Stages measured: `profile_csv`, `load_analytics_table`, `validate_table_schema`, `evaluate_ab_experiment`, `compute_retention_from_flags`.
