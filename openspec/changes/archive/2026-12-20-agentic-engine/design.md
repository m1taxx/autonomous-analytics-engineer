# Design: Agentic AI Engine

## Architecture
```text
User Question + Dataset Schema
        │
        ▼
  [planner]  ◄──── retry (<= max_plan_retries)
        │
        ▼
[param_validator]  (Pydantic / strict allowlist, no eval/exec)
        │
        ▼
 [tool_executor]   (<= max_tool_calls, registers EvidenceRefs)
        │
        ▼
[result_validator] (finiteness, p-value bounds, SRM/sample assumptions)
        │
   valid▼   invalid (with retries left) ──► retry planner
  [synthesizer]    (resolves [[ev_id]] to verified Python values)
```

## Key Safeguards
- **Bounded autonomy**: Every run enforces `AgentLimits` (`max_iterations=5`, `max_tool_calls=10`, `max_plan_retries=2`, `timeout_s=120.0`, `max_history=20`).
- **Evidence References**: Every computed metric gets a deterministic ID (`ev_*`), formatted value, and tool source. Synthesized prose cites `[[ev_id]]` placeholders which the backend substitutes with exact verified values; unresolved refs are stripped/flagged.
- **No raw chain-of-thought**: SSE streams only structured status events (`plan`, `tool`, `validation`, `chart`, `evidence`, `token`, `done`).
- **Backward compatibility**: Existing `/api/v1/chat` and `/api/v1/chat/stream` remain intact.
