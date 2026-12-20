# Proposal: Performance Benchmarks

## Why
Before moving to larger datasets or optional backends, Autonomous Analytics Engineer (AAE) needs reproducible baseline timing and peak RAM measurements for its core deterministic pipeline across 100,000 and 1,000,000 rows without altering the UI or analytics core.

## What Changes
- Add a standalone, deterministic benchmark script (`scripts/benchmark.py`) that generates synthetic CSV datasets (100k and 1M rows), measures wall-clock duration and peak RAM (`tracemalloc`) for profiling, table loading, schema validation, A/B evaluation, and retention analysis, and optionally renders Markdown results.
- Add unit tests (`tests/unit/test_benchmark_script.py`) verifying deterministic synthetic generation and benchmark report formatting on a small dataset.
- Generate and commit `BENCHMARKS.md` with actual reproducible measurements, environment specs, and reproduction instructions.
- Link `BENCHMARKS.md` from `README.md`.
