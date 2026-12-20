# Design: Streaming, Performance & Evaluation

## Architecture
- `ExecutionBudget` (`src/aae/agent/models.py`) carries a monotonic `deadline` and a `threading.Event` `cancel_event`. Every LLM call, SQL query, tool iteration, synthesis, and repair step consumes `budget.step_timeout(cap)` and exits immediately on cancel or exhaustion.
- `research_mode_limits("fast" | "deep")` configures iteration, tool call, retry, and deadline budgets without disabling LLM-first conversation.
- `OllamaProvider.generate_stream()` reads NDJSON chunks line-by-line from `/api/generate` with `stream: true`, `keep_alive: "10m"`, compact JSON payloads, and `options: {num_predict, num_ctx}`.
- `stream_live_research()` runs the worker loop in a background thread feeding a `queue.Queue`, yielding `phase`, `tool`, `evidence`, `validation`, `token`, `replace`, `heartbeat`, and `done` events immediately as they occur. Closing the generator sets `cancel_event`.
- `verify_claims_with_context()` checks clause-local group bindings for every number in multi-group sentences and checks sign/direction consistency.
- `AnalysisCache` stores only validated outputs from deterministic non-chart tools.
