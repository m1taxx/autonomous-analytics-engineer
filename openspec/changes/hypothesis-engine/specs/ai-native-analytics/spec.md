## ADDED Requirements

### Requirement: Exploratory hypothesis criteria
The LLM SHALL be able to attach an optional exploratory criterion to an
analytical tool call. Only server-validated numeric evidence from the current
dataset, execution and source step SHALL determine its outcome.

#### Scenario: Criterion met or not met
- **WHEN** the model declares a numerical comparison with uniquely matching evidence
- **THEN** the system records the evaluated outcome and scoped evidence identifiers
- **AND** the outcome does not establish statistical significance or causality

#### Scenario: Inconclusive criterion
- **WHEN** evidence is missing, incompatible, ambiguous or invalid
- **THEN** the system records an inconclusive criterion and reports the limitation

### Requirement: Sample-based data understanding
The system SHALL provide bounded schema role and possible join hints with
sample scope and no raw cell values in the relationship metadata.

#### Scenario: Candidate join
- **WHEN** compatible same-named columns have overlapping sampled values and a candidate unique key
- **THEN** the system supplies a candidate relationship as a planning hint
- **AND** the hint is not a verified key or established join cardinality
