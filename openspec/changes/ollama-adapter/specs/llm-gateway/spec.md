# Spec Delta: LLM Gateway — Ollama Adapter

## ADDED Requirements

### Requirement: Provide local Ollama HTTP adapter
The system SHALL provide an `OllamaProvider` marked `is_external = False` that sends sanitized aggregate requests to `<base_url>/api/generate` with `stream: false` and the configured `timeout_s`, and parses `response`, `prompt_eval_count`, and `eval_count` into an `LLMResponse` with `estimated_cost_usd = 0.0`.

#### Scenario: Successful Ollama generate response
- **WHEN** Ollama returns HTTP 200 with JSON containing a non-empty `response` string, `prompt_eval_count`, and `eval_count`
- **THEN** `OllamaProvider.generate` returns an `LLMResponse` with that text, those token counts, and `estimated_cost_usd = 0.0`

#### Scenario: Ollama unreachable or connection refused
- **WHEN** the local Ollama daemon is unreachable or times out
- **THEN** running through `LLMGateway.generate_summary` returns a deterministic fallback summary with `used_fallback = True` and a clear `fallback_reason`

#### Scenario: Malformed or empty Ollama response
- **WHEN** Ollama returns non-JSON text, missing `response`, or an empty/whitespace-only `response` string
- **THEN** `OllamaProvider.generate` raises a clear `RuntimeError` so `LLMGateway` falls back deterministically
