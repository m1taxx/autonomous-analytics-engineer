## ADDED Requirements

### Requirement: Deterministic Retention Report Serialization
The `aae.reporting` module SHALL provide `retention_to_dict`, `render_retention_json`, and `render_retention_markdown` for `RetentionReport` results, preserving `None` rates as JSON `null` and Markdown `—`, and keeping empty cohorts explicitly marked.

#### Scenario: Serialize retention report with empty cohort to JSON
- **WHEN** a `RetentionReport` containing an empty cohort (`cohort_size == 0`, `rate=None`, `is_empty=True`) is rendered with `render_retention_json`
- **THEN** the JSON output parses cleanly, includes the cohort with `"is_empty": true`, and encodes its window `"rate"` as `null`

#### Scenario: Render retention report to Markdown
- **WHEN** a `RetentionReport` is rendered with `render_retention_markdown`
- **THEN** the Markdown output contains overall and per-cohort tables with explicit window labels (e.g., `D1`, `D7`), counts, percentages (or `—` when `rate` is `None`), and empty cohort markers

### Requirement: Deterministic A/B Experiment Report Serialization
The `aae.reporting` module SHALL provide `ab_report_to_dict`, `render_ab_json`, and `render_ab_markdown` for `ABExperimentReport` results, preserving all `None` metrics and surfacing SRM, outlier, and borderline flags verbatim.

#### Scenario: Preserve borderline and outlier flags in JSON and Markdown
- **WHEN** an `ABExperimentReport` contains `srm_borderline`, `outliers_detected`, or `borderline_result` flags
- **THEN** `render_ab_json` includes them in the top-level and per-metric `"flags"` lists and `render_ab_markdown` displays them explicitly alongside SRM status, p-values, adjusted p-values, and outlier stats

#### Scenario: Preserve None values without coercing to zero
- **WHEN** a test result contains `None` for `p_value`, `adjusted_p_value`, `relative_diff`, or `z_stat`
- **THEN** JSON serialization emits `null` and Markdown rendering emits `—`

### Requirement: CLI Subcommands for A/B and Retention Reports
The `aae` CLI SHALL expose `aae ab` and `aae retention` subcommands supporting `.csv` and `.xlsx` inputs (`--sheet`), `--format md|json`, and optional `--out` file output while leaving `aae profile` behavior unchanged.

#### Scenario: Run aae ab and write JSON or Markdown report
- **WHEN** a user runs `aae ab <path> --group-col <col> --control <c> --treatment <t>` with `--prop-metrics` and/or `--cont-metrics`
- **THEN** the CLI runs `evaluate_ab_experiment`, renders the requested format to stdout or `--out` (UTF-8), and exits with code `0`

#### Scenario: Run aae retention in flag mode or event/offset mode
- **WHEN** a user runs `aae retention <path>` with either `--flag-cols` or `--user-col` combined with `--event-col` or `--offset-col`
- **THEN** the CLI computes the `RetentionReport`, renders JSON or Markdown to stdout or `--out` (UTF-8), and exits with code `0`

#### Scenario: Invalid inputs return exit code 1 with stderr error
- **WHEN** `aae ab` or `aae retention` receives a missing file, missing column, invalid ratio/window syntax, or conflicting retention flags
- **THEN** the CLI writes an `Error: ...` message to stderr and exits with code `1`
