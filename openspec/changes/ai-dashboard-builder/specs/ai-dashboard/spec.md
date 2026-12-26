# AI Dashboard

## ADDED Requirements

### Requirement: LLM dashboard composition
The system SHALL allow an enabled research planner to select a bounded dashboard layout from current checked evidence and result snapshots.

#### Scenario: Compose a dashboard
- **WHEN** the planner submits a valid dashboard specification
- **THEN** the server builds the metric, chart, and table tiles using existing calculated results.

### Requirement: Verified tile provenance
The system SHALL reject dashboard specifications with unresolved evidence, mismatched execution or dataset scope, or unsupported chart claims.

#### Scenario: Invalid source
- **WHEN** a tile references a nonexistent or mismatched step
- **THEN** no dashboard is materialized from that specification.

### Requirement: Versioned interactive snapshot
The system SHALL render a dashboard artifact with its provenance and support refining it into a new validated version.

#### Scenario: Refine a dashboard
- **WHEN** a user requests a revision and the planner obtains valid current-turn data
- **THEN** a new dashboard version is returned without trusting earlier client-supplied values.
