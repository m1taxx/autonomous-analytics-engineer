# Proposal: Agentic AI Engine

## Why
PR #25 added a conversational AI Analyst tab backed by deterministic keyword routing. To make AAE a reliable Agentic Analytics Platform without sacrificing numerical accuracy, the assistant needs a structured LangGraph workflow with typed tool validation, bounded autonomy limits, result validation, and verifiable Evidence References.

## What Changes
- Add `src/aae/agent/` with:
  - Configurable `AgentLimits` (`max_iterations=5`, `max_tool_calls=10`, `max_plan_retries=2`, `timeout_s=120.0`, `max_history=20`).
  - Typed tool registry and parameter validator (no arbitrary Python execution or shell commands).
  - `EvidenceStore` assigning stable IDs to verified Python calculations and resolving `[[ev_id]]` references in synthesized responses.
  - `ResultValidator` checking finiteness (`NaN`/`Inf`), valid p-value bounds, SRM/sample-size assumptions, and unresolved evidence references.
  - LangGraph `StateGraph`: `planner -> param_validator -> tool_executor -> result_validator -> (retry | synthesizer)`.
- Add `POST /api/v1/agent` and SSE `POST /api/v1/agent/stream` emitting structured execution status events (`plan`, `tool`, `validation`, `chart`, `evidence`, `token`, `done`).
- Update `AiAnalystView` to use `POST /api/v1/agent/stream` and render real tool/validation statuses and clickable/readable Evidence pills.
- Preserve deterministic fallback when no local LLM is configured or when planning fails validation.
