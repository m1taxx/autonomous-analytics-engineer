# Tasks: Performance Benchmarks

- [ ] 1. Implement `scripts/benchmark.py` generating deterministic synthetic CSV datasets and measuring wall-clock time and peak RAM (`tracemalloc`) across profiling, loading, validation, A/B testing, and retention.
- [ ] 2. Add `tests/unit/test_benchmark_script.py` verifying deterministic CSV generation and Markdown rendering on a small dataset.
- [ ] 3. Run `scripts/benchmark.py` for 100,000 and 1,000,000 rows and save verified results to `BENCHMARKS.md`.
- [ ] 4. Run `ruff check .` and `pytest -q`.
- [ ] 5. Archive OpenSpec change `performance-benchmarks` and link `BENCHMARKS.md` in `README.md`.
