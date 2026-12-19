## ADDED Requirements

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
