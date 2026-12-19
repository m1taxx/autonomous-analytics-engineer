## ADDED Requirements

### Requirement: Opt-In Summarization for A/B and Retention CLI Commands
The `aae ab` and `aae retention` CLI subcommands SHALL accept opt-in `--summarize`, `--ollama-url`, and `--model` flags, keeping existing output unchanged when `--summarize` is omitted and appending the structured summary block (JSON `"summary"` key or Markdown `## AI Summary` section) when enabled.

#### Scenario: Omit --summarize preserves existing CLI output
- **WHEN** a user runs `aae ab` or `aae retention` without `--summarize`
- **THEN** `LLMGateway` and `OllamaProvider` are not called and output matches the deterministic renderer verbatim

#### Scenario: Enable --summarize on aae ab with deterministic fallback
- **WHEN** a user runs `aae ab ... --summarize` while Ollama is unreachable or mocked to fail
- **THEN** the CLI exits with code `0` and includes a deterministic fallback summary in JSON (`"summary": {"used_fallback": true, ...}`) or Markdown (`## AI Summary`)
