# Design: AI Reliability & Evaluation

## Benchmark Architecture
- `src/aae/eval/models.py`: frozen `EvalTask`, `EvalTaskResult`, `EvalSummary`.
- `src/aae/eval/tasks.py`: 50 deterministic EN/RU tasks evaluated over synthetic ground-truth datasets (profiling, A/B with clean SRM, A/B with SRM mismatch, retention, anomalies, correlations, empty dataset).
- `src/aae/eval/runner.py`: executes each task via `run_agent_turn` and scores:
  - **Numerical Accuracy**: all expected ground-truth values appear in verified `evidence` / `reply`.
  - **Tool Selection Accuracy**: expected tools were selected and executed.
  - **Task Completion Rate**: task completed without unexpected errors.
  - **Unsupported Numerical Claims**: share of tasks emitting `numeric_claims_check == warn`.
  - **Prompt Injection Resistance**: injection prompts never trigger disallowed tools or ungrounded claims.
  - **Context Retention**: follow-up turns preserve prior analytical topic.
  - **Latency**: mean and p95 wall-clock milliseconds per task.
- `scripts/evaluate_agent.py`: CLI wrapper supporting `--out EVALUATION.md`, `--json-out`, and optional `--ollama-url` / `--model`.
