# Proposal

## Why

AAE has a privacy-gated `LLMGateway` (`src/aae/llm/`) with allowlist sanitization, audit `UsageRecord` metadata, and deterministic fallback, but it currently ships only with `DisabledProvider`. Adding a local **Ollama** adapter and an opt-in `--summarize` CLI flag completes the end-to-end local loop (`CSV/XLSX → DatasetProfile → local LLM summary`) without sending any data to external clouds or pulling heavy SDK dependencies.

## What Changes

- Add `OllamaProvider` (`src/aae/llm/ollama.py`) implementing the `LLMProvider` protocol using only Python's standard library (`urllib.request`, `json`):
  - Marked `is_external = False` (local daemon).
  - Explicit `base_url` (standard local Ollama endpoint on port `11434`, configurable) and `model` (default `qwen2.5`).
  - Sends only the sanitized aggregate JSON payload inside the prompt to `/api/generate` with `stream: false` and `timeout_s`.
  - Parses `response`, `prompt_eval_count`, and `eval_count`; raises explicit `RuntimeError` / `TimeoutError` on invalid JSON, missing/empty `response`, HTTP errors, or connection failures so `LLMGateway` falls back deterministically.
- Add opt-in `--summarize` flag (plus optional `--ollama-url` and `--model`) to `aae profile`:
  - When `--summarize` is omitted, CLI output remains byte-for-byte identical to existing `cli-reporting`.
  - When `--summarize` is passed, `aae profile` calls `LLMGateway(OllamaProvider(...)).generate_summary(profile_to_dict(profile))` and includes the summary + fallback/audit metadata in the Markdown or JSON output.
- Add mocked unit tests covering successful HTTP response parsing, connection errors, malformed responses, and CLI behavior with and without `--summarize`.

**Out of scope for this change:** streaming output, cloud SDK adapters (OpenAI/Anthropic/Gemini), automatic Ollama daemon startup or model pulling, LangGraph, and changes to `src/aae/data/`.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `llm-gateway`: Add a local `OllamaProvider` adapter honoring gateway timeouts, token parsing, and deterministic fallback on connection or malformed-response failures.
- `cli-reporting`: Add opt-in `--summarize` (with `--ollama-url` and `--model`) to `aae profile`, preserving exact existing output when omitted.

## Impact

- New file: `src/aae/llm/ollama.py`.
- Updated exports: `src/aae/llm/__init__.py`.
- Updated CLI: `src/aae/cli.py`.
- New tests: `tests/unit/test_ollama_provider.py` and additional CLI tests in `tests/unit/test_cli.py`.
- Zero new third-party dependencies.
