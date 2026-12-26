## ADDED Requirements

### Requirement: Independent task completion checks
The QA suite SHALL evaluate synthetic analytical tasks against independently calculated expected results and require current-turn evidence for structured artifact checks.

#### Scenario: Incorrect group attribution
- **WHEN** an answer swaps the values of two groups
- **THEN** the answer attribution check fails even if both numbers appear in evidence.

#### Scenario: Stale report refinement
- **WHEN** a report revision is returned with stale execution evidence or incorrect version identity
- **THEN** the refinement check fails.

### Requirement: Compatible model evaluation
The QA comparator SHALL compare completed reports only when their suite version, case oracles and configured time budgets agree.

#### Scenario: Incompatible budgets
- **WHEN** two model reports use different time budgets
- **THEN** the comparator rejects the comparison.
