# performance-benchmarks Specification

## Purpose

TBD - created by archiving change performance-benchmarks. Update Purpose after archive.

## Requirements

### Requirement: Reproducible Synthetic Benchmark Runner
The repository SHALL provide a standalone benchmark script (`scripts/benchmark.py`) that generates deterministic synthetic analytics CSV datasets (supporting 100,000 and 1,000,000 rows) and measures wall-clock duration and peak memory allocation for profiling, table loading, schema validation, A/B testing, and retention calculations without modifying UI or core analytics code.

#### Scenario: Running benchmarks on synthetic datasets
- **WHEN** `scripts/benchmark.py` is executed with specified row counts and a fixed random seed
- **THEN** it cleans up temporary CSV files after execution and prints or writes a structured Markdown report containing timing (seconds) and peak RAM (MiB) for each stage.

### Requirement: Documented Baseline Report
The repository SHALL include `BENCHMARKS.md` recording actual reproducible baseline measurements for 100,000 and 1,000,000 rows along with environment metadata and exact reproduction commands.

#### Scenario: Reviewing benchmark report
- **WHEN** a contributor reads `BENCHMARKS.md`
- **THEN** they find the Python/OS/CPU environment, exact command to reproduce, and tables of measured execution times and peak RAM for both 100k and 1M rows.
