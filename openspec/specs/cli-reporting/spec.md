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
