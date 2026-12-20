# frontend-performance Specification

## Purpose

TBD - created by archiving change frontend-performance. Update Purpose after archive.

## Requirements

### Requirement: Deferred chart library
The web dashboard SHALL exclude Plotly from its static startup import graph and only load the local chart module when a figure is mounted in the active view.

#### Scenario: Closed A/B diagnostics
- **WHEN** an A/B report has interactive chart figures and its diagnostics are collapsed
- **THEN** no Plotly module load is initiated by that disclosure until it opens.

### Requirement: Chart isolation
Chart failures SHALL leave the report data and exports usable; stale asynchronous chart work SHALL NOT mutate the next report or theme.

#### Scenario: Plotly chunk is unavailable
- **WHEN** the chart module cannot load
- **THEN** the chart shows localized error feedback and the report remains available.

### Requirement: Startup budget
The frontend CI SHALL reject a production build whose static startup JavaScript exceeds 300 KiB or includes Plotly.

#### Scenario: Oversized startup bundle
- **WHEN** the production manifest includes a static startup chunk above 300 KiB or referencing Plotly
- **THEN** the startup budget script exits non-zero and fails the CI job.
