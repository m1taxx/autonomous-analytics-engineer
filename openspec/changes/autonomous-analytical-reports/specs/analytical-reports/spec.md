## ADDED Requirements

### Requirement: LLM-designed report
The planner SHALL choose ordered report sections and reference existing current-turn evidence and optional current-turn visualization sources.

#### Scenario: Valid evidence
- **WHEN** a report references validated evidence in the current execution
- **THEN** the system renders server-resolved values and clearly distinguishes AI commentary from facts

#### Scenario: Invalid or missing evidence
- **WHEN** a report references fabricated or stale evidence or independent validation fails
- **THEN** no evidence-bound report is published and the request is identified as incomplete

### Requirement: Versioned reporting and local export
The system SHALL support same-dataset revisions and provide printable offline HTML with sources and static chart images or source data.

#### Scenario: Refining a report
- **WHEN** an existing same-dataset report is refined
- **THEN** the server builds a new version using current evidence only

#### Scenario: Exporting a report
- **WHEN** a user downloads HTML or prints to PDF
- **THEN** the resulting document includes escaped report text, source references and visual snapshots without external network dependencies
