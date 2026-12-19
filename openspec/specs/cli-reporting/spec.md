# cli-reporting Specification

## Purpose

Provide a reproducible command-line interface and deterministic JSON/Markdown report rendering over dataset profiles so users can generate versionable artifacts without writing Python scripts.

## Requirements

### Requirement: Serialize dataset profile to deterministic JSON
The system SHALL render a `DatasetProfile` as valid, UTF-8, deterministic JSON containing dataset metadata, per-column metrics (including `numeric_stats` or `null`), `duplicate_rows`, and `issues`. Repeated renders of the same profile SHALL produce byte-identical output.

#### Scenario: Repeat JSON rendering is byte-identical
- **WHEN** the same `DatasetProfile` is rendered to JSON twice
- **THEN** both outputs are valid JSON strings and are byte-for-byte identical

#### Scenario: Output contains no non-standard types
- **WHEN** a profile containing numeric statistics, booleans, missing values, and quality issues is serialized
- **THEN** serialization succeeds using standard JSON types without custom fallback encoders

### Requirement: Render dataset profile to deterministic Markdown
The system SHALL render a `DatasetProfile` as deterministic UTF-8 Markdown containing:
- a dataset summary (`source_name`, `rows`, `columns`, `duplicate_rows`),
- a Markdown table of columns with dtype, missing count/ratio, unique count, and basic numeric stats when present,
- a data quality issues section listing severity, code, optional target column, and message (or an explicit note when no issues were found).

#### Scenario: Profile with issues renders readable Markdown
- **WHEN** a profile contains `possible_id_column` and `outliers_detected` issues
- **THEN** the rendered Markdown includes the dataset summary, a table row for every column, and both issues clearly labeled with severity and column name

#### Scenario: Profile without issues
- **WHEN** a profile has an empty `issues` list
- **THEN** the rendered Markdown explicitly notes that no quality issues were detected

### Requirement: Profile CSV files via CLI
The system SHALL provide a CLI command `aae profile <path.csv> --format <md|json> [--out <path>]` that profiles the given CSV file, renders the selected format (defaulting to `md`), and writes UTF-8 output either to stdout or to the specified `--out` path (creating missing parent directories).

#### Scenario: Write Markdown report to file
- **WHEN** a user runs `aae profile data.csv --format md --out out/report.md`
- **THEN** the process exits with code `0` and writes a valid UTF-8 Markdown report to `out/report.md`

#### Scenario: Write JSON report to stdout
- **WHEN** a user runs `aae profile data.csv --format json` without `--out`
- **THEN** the process exits with code `0` and prints valid UTF-8 JSON to stdout

### Requirement: Return clear non-zero exit codes on errors
The system SHALL print a concise error message to `stderr` and exit with a non-zero status code when the input CSV does not exist or cannot be decoded as UTF-8.

#### Scenario: Missing input CSV
- **WHEN** a user runs `aae profile missing.csv --format json`
- **THEN** the process exits with a non-zero exit code and writes an error message referencing `missing.csv` to `stderr`

#### Scenario: Invalid UTF-8 input CSV
- **WHEN** a user runs `aae profile bad.csv --format md` on a non-UTF-8 file
- **THEN** the process exits with a non-zero exit code and writes an encoding error message to `stderr`

### Requirement: Support opt-in --summarize flag in aae profile
The `aae profile` CLI command SHALL accept an optional `--summarize` flag (with optional `--ollama-url` and `--model`). When `--summarize` is omitted, CLI output SHALL remain identical to standard `cli-reporting`. When `--summarize` is provided, the CLI SHALL invoke `LLMGateway` with `OllamaProvider` over the sanitized `DatasetProfile` dict and include the resulting summary and `used_fallback` status in the output.

#### Scenario: Default behavior unchanged without --summarize
- **WHEN** a user runs `aae profile data.csv --format json` without `--summarize`
- **THEN** no LLM provider is invoked and the JSON output matches standard `render_json` output byte-for-byte

#### Scenario: JSON output includes summary block with --summarize
- **WHEN** a user runs `aae profile data.csv --format json --summarize`
- **THEN** the JSON output contains the standard profile fields plus a `summary` object with `text`, `used_fallback`, `fallback_reason`, and `usage`

#### Scenario: Markdown output includes Summary section with --summarize
- **WHEN** a user runs `aae profile data.csv --format md --summarize`
- **THEN** the Markdown output appends an `## AI Summary` section containing the summary text (and notes when deterministic fallback was used)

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

### Requirement: Opt-In Summarization for A/B and Retention CLI Commands
The `aae ab` and `aae retention` CLI subcommands SHALL accept opt-in `--summarize`, `--ollama-url`, and `--model` flags, keeping existing output unchanged when `--summarize` is omitted and appending the structured summary block (JSON `"summary"` key or Markdown `## AI Summary` section) when enabled.

#### Scenario: Omit --summarize preserves existing CLI output
- **WHEN** a user runs `aae ab` or `aae retention` without `--summarize`
- **THEN** `LLMGateway` and `OllamaProvider` are not called and output matches the deterministic renderer verbatim

#### Scenario: Enable --summarize on aae ab with deterministic fallback
- **WHEN** a user runs `aae ab ... --summarize` while Ollama is unreachable or mocked to fail
- **THEN** the CLI exits with code `0` and includes a deterministic fallback summary in JSON (`"summary": {"used_fallback": true, ...}`) or Markdown (`## AI Summary`)

### Requirement: Deterministic QueryResult Report Serialization
The `aae.reporting` module SHALL provide `query_result_to_dict`, `render_query_json`, and `render_query_markdown` for `QueryResult`, preserving `columns`, `rows`, `row_count`, `truncated`, `execution_ms`, and `dialect`, and encoding `None` values as JSON `null` and Markdown `—`.

#### Scenario: Serialize QueryResult to JSON with None and truncation flag
- **WHEN** a `QueryResult` containing `None` cell values and `truncated=True` is rendered via `render_query_json`
- **THEN** the JSON output parses cleanly, encodes `None` as `null`, and preserves `"truncated": true` and exact `row_count`

#### Scenario: Render QueryResult to Markdown
- **WHEN** a `QueryResult` is rendered via `render_query_markdown`
- **THEN** the output includes dialect, row count, truncation warning when truncated, and a Markdown table with `—` for `None` cells

### Requirement: Read-Only SQL CLI Subcommand
The `aae` CLI SHALL expose `aae sql --db <url_or_path> --query <sql>` with `--max-rows`, `--timeout`, `--format md|json`, and `--out`, delegating execution strictly to `execute_readonly_url` and rejecting mutations with exit code `1`.

#### Scenario: Run read-only SELECT via aae sql
- **WHEN** a user runs `aae sql --db <sqlite_db> --query "SELECT ..." --format json`
- **THEN** the CLI outputs valid JSON matching `QueryResult` and exits with code `0`

#### Scenario: Reject mutating SQL statement via aae sql
- **WHEN** a user runs `aae sql --db <sqlite_db> --query "DELETE FROM users"`
- **THEN** the CLI prints an `Error: ...` message to stderr and exits with code `1`

### Requirement: SQL Input Mode for aae ab and aae retention
The `aae ab` and `aae retention` CLI subcommands SHALL accept `--db` and `--sql` (with optional `--max-rows` and `--timeout`) as an alternative to a local CSV/XLSX `path`, routing SQL output through `table_from_query_result` into the existing analytics, reporting, and `--summarize` pipeline.

#### Scenario: Run aae ab directly from SQLite database
- **WHEN** a user runs `aae ab --db <sqlite_db> --sql "SELECT version, retention_1, sum_gamerounds FROM players" --group-col version --control A --treatment B --prop-metrics retention_1`
- **THEN** the CLI executes the read-only query, computes the A/B report, renders JSON or Markdown, and exits with code `0`

#### Scenario: Conflicting file path and SQL flags return exit code 1
- **WHEN** a user passes both positional `path` and `--db`/`--sql`, or passes only one of `--db` / `--sql`
- **THEN** the CLI prints an `Error: ...` message to stderr and exits with code `1`

### Requirement: Declarative JSON Schema Loading
The `aae.validation` module SHALL provide `schema_from_dict` and `load_table_schema` to parse UTF-8 JSON schema definitions into immutable `TableSchema` and `ColumnRule` contracts, raising `ValueError` for invalid structures or unsupported logical types.

#### Scenario: Load valid JSON schema contract
- **WHEN** a caller loads a JSON schema specifying `name`, optional `strict_columns`, and `columns` rules (`name`, `dtype`, `required`, `nullable`, `min_value`, `max_value`, `allowed_values`, `unique`)
- **THEN** `load_table_schema` returns a frozen `TableSchema` matching all declared rules

#### Scenario: Invalid logical dtype raises ValueError
- **WHEN** a JSON schema contains an unsupported `dtype` value or missing required `name`/`columns` fields
- **THEN** `load_table_schema` raises `ValueError` describing the invalid field

### Requirement: Deterministic Validation Report Serialization
The `aae.reporting` module SHALL provide `validation_report_to_dict`, `render_validation_json`, and `render_validation_markdown` for `SchemaValidationReport`, preserving `is_valid`, violation counts, codes, columns, and sample examples.

#### Scenario: Render invalid SchemaValidationReport to JSON and Markdown
- **WHEN** a `SchemaValidationReport` with violations is rendered to JSON and Markdown
- **THEN** JSON emits `"is_valid": false` with full violation objects and Markdown renders a summary and violations table with code, column, count, and examples

### Requirement: Schema Validation CLI Subcommand
The `aae` CLI SHALL expose `aae validate` accepting either a local CSV/XLSX `path` or read-only `--db` + `--sql`, plus required `--schema <schema.json>`, `--format md|json`, and optional `--out`.

#### Scenario: Valid dataset returns exit code 0
- **WHEN** `aae validate` validates a dataset that satisfies all rules in `--schema`
- **THEN** the CLI writes the JSON or Markdown report and exits with code `0`

#### Scenario: Dataset with violations outputs report and returns exit code 1
- **WHEN** `aae validate` validates a dataset violating one or more schema rules
- **THEN** the CLI still writes the full JSON or Markdown report describing violations and exits with code `1`
