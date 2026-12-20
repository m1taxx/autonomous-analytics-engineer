# agentic-engine Specification

## Purpose

TBD - created by archiving change agentic-engine. Update Purpose after archive.

## Requirements

### Requirement: Bounded Agentic Planning Graph
The system SHALL execute analytical questions through a LangGraph workflow (`planner -> param_validator -> tool_executor -> result_validator -> synthesizer`) enforcing configurable limits (`max_iterations=5`, `max_tool_calls=10`, `max_plan_retries=2`, `timeout_s=120.0`, `max_history=20`).

#### Scenario: Bounded retry after invalid plan or validation failure
- **WHEN** a tool plan fails parameter validation or result checks
- **THEN** the graph retries planning up to `max_plan_retries` times before falling back to a safe deterministic plan without exceeding `max_iterations` or `max_tool_calls`.

### Requirement: Typed Tool Registry Without Arbitrary Execution
The system SHALL expose only allowlisted analytical tools validated via strict typed parameter schemas and SHALL reject unknown tools, extra fields, or arbitrary code execution requests.

#### Scenario: Unknown tool or invalid parameter rejected
- **WHEN** a planner outputs an unregistered tool name or invalid parameter
- **THEN** `param_validator` rejects the call with a structured validation error and never invokes arbitrary code.

### Requirement: Evidence References and Result Validation
The system SHALL register verified numeric metrics as structured Evidence References (`id`, `label`, `value`, `source`), validate finiteness and statistical assumptions (including `p_value` bounds and SRM warnings), and resolve `[[ev_id]]` references in synthesized responses.

#### Scenario: Verified metric substitution
- **WHEN** Python computes a metric and records it under an evidence ID
- **THEN** the final response resolves `[[ev_id]]` to the exact verified value and includes the structured evidence list in the API response and SSE stream.
