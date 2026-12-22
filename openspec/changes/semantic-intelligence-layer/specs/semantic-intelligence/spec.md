## ADDED Requirements

### Requirement: Schema-bound semantic proposals
The research planner SHALL be able to propose field meanings, metric definitions and candidate joins as optional context without creating verified evidence.

#### Scenario: Proposed definition references an existing column
- **WHEN** a planner decision includes a valid semantic proposal referencing the current schema
- **THEN** the system records it as proposed unverified context and makes it available for subsequent decisions in the same research turn

#### Scenario: Invalid reference or risky aggregation
- **WHEN** a proposal references a missing column, missing ratio denominator, or risky aggregation or join
- **THEN** the system rejects invalid references or records appropriate warnings without executing the proposal or marking it verified

### Requirement: Separate semantics from evidence
The system SHALL expose semantic proposals as unverified timeline context and SHALL NOT treat them as verified calculations or authoritative business definitions.

#### Scenario: Proposed business glossary during research
- **WHEN** the planner updates semantic context
- **THEN** the timeline exposes the proposal and warnings with verified false, and synthesis treats them as tentative definitions
