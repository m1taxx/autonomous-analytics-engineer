# UI redesign

## Purpose

Provide an offline-first, responsive analytics dashboard with an evidence-first visual hierarchy and accessible optical glass controls, preserving deterministic results and existing workflows.

## Requirements

### Requirement: Offline-first Graphite visual system
The dashboard SHALL use a responsive Graphite Liquid Glass styling system, maintain light and dark themes and serve photographic assets locally.

#### Scenario: Offline dashboard build
- **WHEN** the dashboard is built and served locally
- **THEN** its design assets require no external network request.

### Requirement: Evidence-first experiment view
The A/B view SHALL render server-computed rates, SRM status, group allocation and significance, without changing analysis or dropping diagnostics.

#### Scenario: Borderline SRM and missing rate
- **WHEN** a report includes borderline SRM or a missing rate
- **THEN** the warning and missing value remain explicit, and statistics and exports preserve the server result.

### Requirement: Responsive settings and navigation
The redesigned UI SHALL preserve access to existing settings, run and export actions and all five sections, including narrow screens.

#### Scenario: Experiment configuration
- **WHEN** an analyst opens configuration after a report
- **THEN** they can edit parameters and evaluate again.
