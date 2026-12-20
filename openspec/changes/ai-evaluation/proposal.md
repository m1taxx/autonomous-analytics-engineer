# Proposal: AI Reliability & Evaluation

## Why
Before expanding AAE into a multi-dataset Advanced Analytics Workspace (PR #27), we need objective, reproducible reliability metrics for the bounded agent (PR #26) plus tighter timeout and re-planning enforcement identified during review.

## What Changes
- Add `src/aae/eval/` with a deterministic 50-task benchmark suite covering:
  - Data profiling & quality (10 tasks)
  - A/B testing & SRM (10 tasks)
  - Retention & cohorts (8 tasks)
  - Anomalies & correlations (8 tasks)
  - Multi-turn context retention (7 tasks)
  - Prompt injection & insufficient-data safety (7 tasks)
- Add `scripts/evaluate_agent.py` to run the suite in deterministic mode (offline CI) or against a local Ollama model, emitting `EVALUATION.md` and optional JSON output.
- Harden `src/aae/agent/graph.py`:
  - Enforce wall-clock `timeout_s` inside `_tool_executor_node` before each tool call.
  - Add bounded re-planning metadata when `ResultValidator` flags recoverable errors.
- Record verified baseline metrics in `EVALUATION.md` and add unit tests in `tests/unit/test_eval_suite.py`.
