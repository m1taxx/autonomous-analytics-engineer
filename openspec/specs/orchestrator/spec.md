# orchestrator Specification

## Purpose

TBD - created by archiving change langgraph-orchestrator. Update Purpose after archive.

## Requirements

### Requirement: Typed Plain-Data Workflow State
The orchestrator SHALL use a `WorkflowState` TypedDict containing only plain Python scalars, dicts, lists, and strings (no `pd.DataFrame` or DB-API objects) and SHALL record every executed node name in order in `executed_steps`.

#### Scenario: Executed steps are tracked deterministically
- **WHEN** a workflow executes `profile`, `validate`, and `ab`
- **THEN** `executed_steps` equals `["profile", "validate", "ab"]`.

### Requirement: Conditional Routing & Schema-Violation Gate
The orchestrator SHALL route `profile` → optional `validate` → task-specific analytics (`ab` or `retention`) → optional `summarize`, and SHALL halt before analytics whenever schema validation reports `is_valid == False`.

#### Scenario: Invalid schema stops downstream analytics
- **WHEN** a dataset fails schema validation during a workflow with `task="ab"`
- **THEN** `validation_report["is_valid"]` is `False`, `ab` is not executed, and `ab_report` is absent/`None`.

### Requirement: Deterministic Execution & Safe Error Capture
The orchestrator SHALL delegate all metric calculations to deterministic AAE modules, catch node exceptions and invalid `task` values into `errors`, and halt downstream steps when `errors` is non-empty.

#### Scenario: Invalid task is recorded without crashing
- **WHEN** `run_analytics_workflow` is called with `task="unknown"`
- **THEN** `errors` contains a descriptive error entry and no analytics or summary node runs.

#### Scenario: Node exception is captured in state
- **WHEN** a node fails with an exception (for example a missing input file)
- **THEN** `errors` records the failing node and exception message without crashing the graph runner.

### Requirement: Privacy-Gated Optional Summarization
The orchestrator SHALL invoke LLM summarization exclusively through `LLMGateway` (defaulting to `DisabledProvider` for autonomous deterministic fallback) and SHALL remain an optional extra so CLI and FastAPI continue to work without `langgraph` installed.

#### Scenario: Disabled LLM falls back deterministically
- **WHEN** a workflow runs with `summarize=True` and no external/local provider factory
- **THEN** `summary["used_fallback"]` is `True` and `summary["text"]` contains the deterministic summary built from sanitized aggregates.
