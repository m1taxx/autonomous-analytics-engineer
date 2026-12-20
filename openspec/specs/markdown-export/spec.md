# markdown-export Specification

## Purpose

Provide useful, structurally valid Markdown reports and convenient copying without changing analytics or API contracts.

## Requirements

### Requirement: Evidence in Markdown Reports
The dashboard SHALL include quality issues in dataset profiles, continuous test statistics in A/B reports, per-cohort retention windows in retention reports, and any returned AI summary with fallback provenance.

#### Scenario: Reports contain additional evidence
- **WHEN** a report contains quality issues, continuous tests, cohorts or a summary
- **THEN** the applicable Markdown export includes the evidence without recalculating metrics and preserves unavailable statistics as em dashes.

### Requirement: Markdown Table Integrity
The dashboard SHALL escape untrusted text containing pipes, line breaks and HTML in Markdown tables across report types, including SQL query results.

#### Scenario: A label or SQL cell contains special characters
- **WHEN** table content includes pipes or line breaks
- **THEN** the content remains in its intended Markdown cell rather than forming new rows or columns.

### Requirement: Copy Markdown
The dashboard SHALL offer clipboard copying of the same Markdown used for downloads with temporary success or error feedback.

#### Scenario: Clipboard access is allowed or denied
- **WHEN** the user selects Copy Markdown
- **THEN** the dashboard displays Copied only after successful writing, otherwise offers the existing download option.
