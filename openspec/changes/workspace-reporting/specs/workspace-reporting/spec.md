# workspace-reporting Specification

## Purpose
Provide local-first analysis history, saved report reopening, side-by-side comparison, safe printable PDF export, and responsive/performance polish across the AAE web dashboard.

## ADDED Requirements

### Requirement: Local Analysis History and Reopening
The dashboard SHALL automatically record completed analysis reports in bounded local browser storage (with safe error fallback) and allow users to filter, reopen into the corresponding tab, delete individual entries, or clear history.

#### Scenario: User completes an analysis and reopens it later
- **WHEN** a user runs an analysis (Profile, Validation, A/B, Retention, or Autonomous) and opens the Workspace tab
- **THEN** the saved entry appears with timestamp, kind, source name, and headline metrics, and clicking Open restores the full report in its view

### Requirement: Side-by-Side Report Comparison
The Workspace view SHALL allow selecting any two saved reports and comparing their metadata and headline metrics side by side, showing numeric deltas when both metrics are finite numbers.

#### Scenario: Comparing two saved reports
- **WHEN** a user selects Report A and Report B in the Workspace comparison panel
- **THEN** a responsive table displays values for both reports and the numeric difference for shared numeric metrics

### Requirement: Safe Printable PDF Export
The `ExportButtons` control SHALL offer `Export PDF` alongside JSON, Markdown, and Copy Markdown, escaping all report text before rendering a printable document without external dependencies.

#### Scenario: Printing a report to PDF
- **WHEN** a user clicks Export PDF on any report view
- **THEN** a clean HTML-escaped printable report is prepared and triggers printing without exposing raw HTML injection

### Requirement: Initial Bundle Performance
The dashboard SHALL lazy-load secondary views (`WorkspaceView`, `SqlEditorView`) to keep the initial JavaScript bundle within the startup performance budget.

#### Scenario: Building production frontend
- **WHEN** `npm run build` compiles the dashboard
- **THEN** secondary views are emitted in deferred chunks and the main entry bundle stays below the startup budget
