# Proposal: Final E2E Tests

## Why
Before tagging `v0.1.0-beta`, Autonomous Analytics Engineer (AAE) needs an autonomous, deterministic end-to-end test suite verifying that all core layers (SQLite, schema validation, profiling, A/B testing, retention, CLI, FastAPI + Plotly, LangGraph orchestrator, and MCP over `stdio`) agree on exact metric values without depending on local datasets, internet access, Ollama, or paid APIs.

## What Changes
- Add `tests/e2e/test_full_pipeline_e2e.py` covering a deterministic synthetic dataset and SQLite database with precomputed ground-truth expectations:
  - **Metric correctness**: verify exact row/column counts, missing counts, duplicate counts, SRM counts, retention rates, and A/B proportion estimates against known analytical values.
  - **Cross-interface consistency**: confirm identical analytical results across CLI, FastAPI, LangGraph orchestrator, and MCP tools.
  - **MCP `stdio` transport integration**: spawn an actual subprocess running `create_mcp_server(...).run()` over `stdio` and exchange real MCP client requests (`list_tools`, `call_tool`) via `mcp.client.stdio`.
  - **Determinism**: repeat execution yields identical JSON-serializable analytical outputs.
  - **Autonomy & zero skips**: runs offline without Ollama, external APIs, or local `players.csv`, and executes in CI on both Ubuntu and Windows with all extras installed.
  - **Security & failure gates**: verify schema-violation gating in LangGraph, SQL mutation blocking in MCP, and `allowed_roots` containment.
- Update `README.md` with E2E coverage, documented limitations, and `v0.1.0-beta` readiness summary.

## Out of Scope
- Adding new product features, Kubernetes, Airflow, or cloud deployment.
- Calling external LLM APIs or requiring a running Ollama instance during tests.
