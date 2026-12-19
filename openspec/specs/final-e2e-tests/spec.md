# final-e2e-tests Specification

## Purpose

TBD - created by archiving change final-e2e-tests. Update Purpose after archive.

## Requirements

### Requirement: Ground-Truth E2E Metric Verification
The test suite SHALL include an autonomous end-to-end test module (`tests/e2e/test_full_pipeline_e2e.py`) using a deterministic synthetic CSV and SQLite dataset to verify calculated metrics against precomputed ground-truth values without internet access, Ollama, paid APIs, or external local datasets.

#### Scenario: Exact metric assertions
- **WHEN** `tests/e2e/test_full_pipeline_e2e.py` executes
- **THEN** profiling (`rows`, `columns`, `duplicate_rows`, missing count), retention rates (`0.7`, `0.3`), and A/B group proportions (`0.6` vs `0.8`, `0.2` vs `0.4`) match their exact expected values

### Requirement: Cross-Interface Consistency and Determinism
The E2E suite SHALL confirm that CLI, FastAPI, LangGraph orchestrator, and MCP return identical analytical results for the same input dataset and that repeated runs produce deterministic output.

#### Scenario: Consistent outputs across interfaces
- **WHEN** the synthetic dataset is analyzed via CLI, FastAPI, LangGraph, and MCP
- **THEN** all four interfaces report identical row/column counts, retention rates, and A/B group metrics

### Requirement: Real MCP stdio Transport Integration
The E2E suite SHALL execute a real MCP client-server exchange over `stdio` transport against `create_mcp_server` running in a subprocess.

#### Scenario: End-to-end stdio tool calls and safety checks
- **WHEN** an MCP client connects over `stdio`
- **THEN** all 5 tools are listed and return valid ground-truth JSON results, while path escapes and SQL mutations are blocked without modifying the SQLite database

### Requirement: Mandatory CI Execution Without Optional Skips
All tests in `tests/e2e/test_full_pipeline_e2e.py` SHALL execute in GitHub Actions CI on both Ubuntu and Windows with zero skips for missing optional packages.

#### Scenario: Zero skips in E2E suite
- **WHEN** `pytest tests/e2e -q` runs in CI or locally with `.[api,orchestrator,viz,mcp,dev]` installed
- **THEN** every E2E test passes with `0 skipped`
