# Spec Delta: CLI and Reporting — Opt-in Summarize

## ADDED Requirements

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
