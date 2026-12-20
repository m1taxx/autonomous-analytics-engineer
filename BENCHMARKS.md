# Performance Benchmarks

Reproducible baseline timings and peak Python memory allocations (`tracemalloc`) for Autonomous Analytics Engineer (AAE)'s deterministic core pipeline.

## Environment

- **Date:** 2026-12-20 08:33 UTC
- **AAE version:** `0.3.0b0`
- **Python:** `3.15.2` (CPython)
- **OS:** `Windows 11` (AMD64)
- **Logical CPUs:** `16`
- **Synthetic seed:** `42`
- **Continuous metric (Mann-Whitney U):** `enabled`

## How to Reproduce

```bash
python scripts/benchmark.py --rows 100000 1000000 --seed 42 --out BENCHMARKS.md
```

Synthetic CSV files are generated inside a temporary directory and deleted automatically after each dataset run. No UI or analytics core code was modified.

## Synthetic Dataset Schema

- `user_id` (`int`, unique, non-null)
- `version` (`str`: `control` / `treatment`, ~50/50 split)
- `retention_1` (`int`: `0` / `1`)
- `retention_7` (`int`: `0` / `1`, conditional on `retention_1 == 1`)
- `score` (`float`, ~2% missing, skewed non-negative exponential distribution)

## Results

### 100,000 rows (2.42 MiB CSV)

| Stage | Time (s) | Peak RAM (MiB) | Notes |
| --- | ---: | ---: | --- |
| Profiling (`profile_csv`) | 0.207 | 10.54 | 100,000 rows, 3 issues |
| Load (`load_analytics_table`) | 1.013 | 19.01 | 100,000 rows in memory |
| Validation (`validate_table_schema`) | 0.426 | 7.50 | valid=True, violations=0 |
| A/B Test (`evaluate_ab_experiment`) | 1.466 | 11.24 | SRM=ok, props=2, cont=1 |
| Retention (`compute_retention_from_flags`) | 0.507 | 0.01 | 100,000 users, 2 cohorts |
| **Total (sum of stages)** | **3.619** | **19.01 (max)** | — |

### 1,000,000 rows (25.16 MiB CSV)

| Stage | Time (s) | Peak RAM (MiB) | Notes |
| --- | ---: | ---: | --- |
| Profiling (`profile_csv`) | 0.830 | 117.19 | 1,000,000 rows, 3 issues |
| Load (`load_analytics_table`) | 8.971 | 190.72 | 1,000,000 rows in memory |
| Validation (`validate_table_schema`) | 3.816 | 60.00 | valid=True, violations=0 |
| A/B Test (`evaluate_ab_experiment`) | 14.430 | 113.21 | SRM=ok, props=2, cont=1 |
| Retention (`compute_retention_from_flags`) | 5.054 | 0.01 | 1,000,000 users, 2 cohorts |
| **Total (sum of stages)** | **33.101** | **190.72 (max)** | — |

## Methodology Notes

- Wall-clock times are measured with `time.perf_counter()` per stage.
- Peak memory reflects Python heap allocations tracked by `tracemalloc` within each stage after `gc.collect()`, not total OS process RSS (Pandas/NumPy C allocations outside Python's allocator are excluded by `tracemalloc`).
- `load_analytics_table` is measured separately from `evaluate_ab_experiment`, `validate_table_schema`, and `compute_retention_from_flags` because those three stages operate on the in-memory `AnalyticsTable`.
