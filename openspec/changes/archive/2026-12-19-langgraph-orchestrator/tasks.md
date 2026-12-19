## 1. Packaging & CI
- [x] 1.1 Add optional `orchestrator` extra to `pyproject.toml` (`langgraph>=1.0`)
- [x] 1.2 Update `.github/workflows/ci.yml` to install `.[api,orchestrator,dev]`

## 2. Orchestrator Package
- [x] 2.1 Create `src/aae/orchestrator/state.py` with `WorkflowState` TypedDict
- [x] 2.2 Create `src/aae/orchestrator/graph.py` with `build_analytics_graph` and `run_analytics_workflow`
- [x] 2.3 Create `src/aae/orchestrator/__init__.py` exporting public API

## 3. Verification
- [x] 3.1 Add `tests/unit/test_orchestrator.py` covering routing, schema-violation gate, invalid task, node exception capture, and disabled LLM fallback
- [x] 3.2 Run `ruff check .` and `pytest -q` and confirm all checks pass
