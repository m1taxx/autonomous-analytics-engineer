# Design: LangGraph Orchestrator (`langgraph-orchestrator`)

## Graph Flow
1. `START` → `profile`
2. If `schema` is provided → `validate`; else route by `task` (`"ab"` → `ab`, `"retention"` → `retention`, `"profile"` → summary gate).
3. After `validate`:
   - If validation failed (`is_valid == False`) or `errors` is non-empty → `END` (downstream analytics are **skipped** to preserve safety).
   - Otherwise route by `task` (`"ab"` → `ab`, `"retention"` → `retention`, `"profile"` → summary gate).
4. After `ab` or `retention`: if `summarize=True` and `errors` is empty → `summarize`; else `END`.
5. `summarize` always calls `LLMGateway` (default `DisabledProvider` for autonomous fallback) and transitions to `END`.

## State Contract (`WorkflowState`)
Plain JSON-friendly fields only: `file_path`, `sheet_name`, `task`, `schema`, `ab_params`, `retention_params`, `summarize`, `profile_report`, `validation_report`, `ab_report`, `retention_report`, `summary`, `errors`, `executed_steps`.

## Boundaries & Safety
- All calculations remain strictly deterministic inside existing `aae.data`, `aae.validation`, and `aae.analytics` functions.
- Exceptions raised inside any node are caught and appended to `errors` (`"<node>: <ExceptionType>: <message>"`) so routing stops downstream steps cleanly instead of crashing mid-graph.
- `langgraph` is strictly optional (`pip install -e ".[orchestrator]"`), leaving CLI and FastAPI imports unaffected when not installed.
