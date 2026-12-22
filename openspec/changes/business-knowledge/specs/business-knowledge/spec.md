## ADDED Requirements

### Requirement: Explicit business definition confirmation
The system SHALL only store a business definition after explicit user confirmation, separately from analytical evidence.

#### Scenario: Proposed definition confirmed
- **WHEN** the user confirms a syntactically valid proposed field meaning, metric rule or join relationship
- **THEN** the definition is retained for the conversation and exact research scope and marked as user-confirmed, not verified calculation evidence

#### Scenario: Local research on the same scope
- **WHEN** a local planner processes the same conversation and dataset scope
- **THEN** it receives only saved definitions valid against current schema as separate business context

#### Scenario: External provider or changed scope
- **WHEN** an external provider is used or the research scope differs
- **THEN** the saved glossary is not injected into that planner context

### Requirement: Knowledge lifecycle
The system SHALL support listing, replacing and deleting confirmed definitions, and shall respect conversation deletion.

#### Scenario: Removing confirmed definitions
- **WHEN** a user deletes an entry or clears its conversation memory
- **THEN** the relevant local and durable glossary data is removed without affecting another conversation
