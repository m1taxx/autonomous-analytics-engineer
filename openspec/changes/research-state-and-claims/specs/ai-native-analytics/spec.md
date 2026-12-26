## ADDED Requirements

### Requirement: Typed Research State and Intelligent Result Reuse
The research runner MUST maintain a typed `ResearchState` scoped by `dataset_fingerprint`, `research_scope`, and canonical filter signature, and MUST reuse prior successful computation results instead of re-executing identical calls while preserving global iteration and retry limits.

#### Scenario: Identical successful call is reused without recomputation
- **WHEN** the LLM requests a tool with identical parameters, filters, dataset fingerprint, and scope as a previously succeeded step
- **THEN** the runner does not re-execute the tool, returns the stored structured result with original `source_step_id` and `evidence_ids`, emits a `reused` timeline step, and informs the LLM that the result is already available without auto-completing the turn.

#### Scenario: Modified filter executes a fresh computation
- **WHEN** the LLM requests the same tool with different filter conditions or a different dataset fingerprint
- **THEN** the runner treats it as a cache miss and executes a new computation isolated from prior state.

### Requirement: Explicit Research Completion Control
The planner `finish` action MUST support completion assessment fields (`completed_parts`, `remaining_parts`, `evidence_sufficient`, `needs_more_checks`, `limitations`) and surface unfinished investigations as `incomplete_research`.

#### Scenario: Partial investigation is reported honestly
- **WHEN** the model finishes with `evidence_sufficient: false` or non-empty `remaining_parts`
- **THEN** the turn is marked `incomplete_research` rather than fully complete, and the timeline displays completed and remaining parts clearly.

### Requirement: Structured Analytical Claims Validation
Synthesis MUST support structured analytical claims (`fact`, `comparison`, `hypothesis`, `recommendation`, `limitation`) with server-side `EvidenceStore` resolution and strict metric, group, condition, and unit binding for factual and comparative claims while permitting qualitative hypotheses and recommendations.

#### Scenario: Swapped group or unsupported number in a factual claim is rejected
- **WHEN** a `fact` or `comparison` claim references a missing `evidence_id`, binds a metric value to the wrong group, mismatches unit, or introduces an unverified number
- **THEN** the validator rejects the claim with a structured diagnostic reason and never presents it as verified.
