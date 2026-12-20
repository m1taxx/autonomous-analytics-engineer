# Tasks: Performance Benchmarks

- [x] 1. Implement `scripts/benchmark.py` generating deterministic synthetic CSV datasets and measuring wall-clock time and peak RAM (`tracemalloc`) across profiling, loading, validation, A/B testing, and retention.
- [x] 2. Add `tests/unit/test_benchmark_script.py` verifying deterministic CSV generation and Markdown rendering on a small dataset.
- [x] 3. Run `scripts/benchmark.py` for 100,000 and 1,000,000 rows and save verified results to `BENCHMARKS.md`.
- [x] 4. Run `ruff check .` and `pytest -q`.
- [x] 5. Archive OpenSpec change `performance-benchmarks` and link `BENCHMARKS.md` in `README.md`.
