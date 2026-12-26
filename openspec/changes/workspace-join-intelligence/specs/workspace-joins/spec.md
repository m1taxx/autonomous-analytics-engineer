## ADDED Requirements

### Requirement: Candidate join diagnostics
The system SHALL provide bounded aggregate diagnostics for detected candidate keys and keep all raw key values out of the diagnostics.

#### Scenario: Match duplicates
- **WHEN** repeated nonempty keys match on both sides
- **THEN** the diagnostics identify multiplicity and the timeline warns about repeated rows.

#### Scenario: Insufficient scan budget
- **WHEN** full scanning exceeds the available budget
- **THEN** the candidate remains sample-only without a full cardinality claim.

### Requirement: Workspace aliases
The system SHALL preserve uploaded tables under distinct aliases and reserve dataset for the primary table.

#### Scenario: Colliding filenames
- **WHEN** multiple uploads normalize to an occupied table name
- **THEN** the new upload receives an unused suffixed alias.
