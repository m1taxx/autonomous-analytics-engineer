## ADDED Requirements

### Requirement: Inspect chart coordinates
The interface SHALL expose source coordinates for supported paired scalar traces and preserve the source figure.

#### Scenario: Unsupported figure
- **WHEN** the chart is a heatmap or lacks explicit paired coordinates
- **THEN** the coordinate toggle is omitted.

### Requirement: Browse bounded results
Users SHALL be able to search and sort the full returned snapshot without changing its source order.

#### Scenario: Search after pagination
- **WHEN** the user searches while on a later page
- **THEN** matching rows are shown starting on the first page and the snapshot limit remains visible.
