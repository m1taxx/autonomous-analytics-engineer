# Proposal: LangGraph Orchestrator (`langgraph-orchestrator`)

## Why
AAE now has deterministic profiling, schema validation, A/B testing, retention analytics, reporting, a privacy-gated LLM Gateway, CLI, and FastAPI. Introducing a minimal, optional LangGraph `StateGraph` orchestrator ties these modules into a reproducible, stateful pipeline with conditional routing and audit-friendly step tracking — without rewriting core analytics modules or adding hard dependencies to the CLI/API.

## What Changes
- Add optional `[project.optional-dependencies].orchestrator` in `pyproject.toml` (`langgraph>=1.0`).
- Add `src/aae/orchestrator/` (`state.py`, `graph.py`, `__init__.py`):
  - `WorkflowState` (`TypedDict`) containing only plain Python scalars, dicts, lists, and execution metadata (no `pd.DataFrame` or DB-API objects).
  - `build_analytics_graph(llm_provider_factory=...)` and `run_analytics_workflow(...)` orchestrating `profile` → optional `validate` → conditional `ab` / `retention` → optional `summarize` (via `LLMGateway`).
  - Schema-violation gate: if `validate` reports `is_valid == False`, downstream analytics (`ab` / `retention`) are skipped cleanly and the violation report is preserved.
  - Execution tracking via `executed_steps` and structured error capture via `errors` (invalid `task`, missing params, node exceptions).
- Update `.github/workflows/ci.yml` to install `.[api,orchestrator,dev]` so CI validates all layers on Ubuntu/3.12 and Windows/3.15.
- Add `tests/unit/test_orchestrator.py` covering conditional routing, schema gate, invalid `task`, node exception handling, and disabled LLM fallback.
- Out of scope: checkpointing, multi-user sessions, autonomous SQL generation.
