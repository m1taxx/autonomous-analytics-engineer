# llm-gateway Specification

## Purpose

Provide a controlled, privacy-first gateway that summarizes deterministic dataset profile reports using pluggable LLM providers while preventing raw data leakage, enforcing explicit permission for external providers, recording usage metadata, and falling back deterministically when unavailable.

## Requirements

### Requirement: Allowlist-only report sanitization
Before any report payload is passed to a provider, the system SHALL construct a sanitized copy containing only allowlisted aggregate keys:
- `info` (`rows`, `columns`, `source_name`)
- `columns` entries (`name`, `dtype`, `missing_count`, `missing_ratio`, `unique_count`, `numeric_stats` with `min`, `max`, `mean`, `median`, `std`)
- `duplicate_rows`
- `issues` entries (`code`, `severity`, `message`, `column`)

Any unexpected top-level or nested keys (such as raw row samples or PII fields) SHALL be stripped.

#### Scenario: Unexpected raw fields are stripped
- **WHEN** a report dictionary contains extra keys like `sample_rows` or `raw_emails`
- **THEN** the sanitized payload passed to the provider excludes those keys while preserving allowed aggregate metrics and issues

### Requirement: Explicit permission gate for external providers
The system SHALL block calls to providers marked as external (`is_external = True`) unless `allow_external = True` is explicitly provided. When blocked, the gateway SHALL NOT invoke the external provider and SHALL return a deterministic fallback summary with `used_fallback = True` and a clear reason.

#### Scenario: External provider blocked by default
- **WHEN** `generate_summary` is called with an external provider and default `allow_external = False`
- **THEN** the provider is never called, `used_fallback` is `True`, and the fallback summary summarizes the dataset dimensions and detected issues deterministically

#### Scenario: External provider allowed explicitly
- **WHEN** `generate_summary` is called with an external provider and `allow_external = True`
- **THEN** the provider receives only the sanitized payload and its response is returned with `used_fallback = False`

### Requirement: Structured usage and audit metadata
Every call to `generate_summary` SHALL return a `SummaryResult` containing the summary text, `used_fallback`, optional `fallback_reason`, and a `UsageRecord` with `provider`, `model`, `latency_ms`, `input_tokens`, `output_tokens`, and `estimated_cost_usd`.

#### Scenario: Successful provider call records audit fields
- **WHEN** a provider responds within timeout with token counts
- **THEN** `SummaryResult.usage` records the provider name, model name, non-negative `latency_ms`, token counts, and estimated cost

### Requirement: Deterministic fallback on provider failure or timeout
When the provider raises an error or exceeds the configured timeout, the gateway SHALL catch the failure and return a deterministic fallback summary derived directly from the sanitized aggregate report, setting `used_fallback = True` and populating `fallback_reason`.

#### Scenario: Provider raises timeout or runtime error
- **WHEN** a configured provider raises `TimeoutError` or `RuntimeError`
- **THEN** `generate_summary` does not crash, sets `used_fallback = True`, records the failure reason, and produces a deterministic summary covering dataset size, duplicate rows, and issue counts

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

### Requirement: Allowlist Sanitization for A/B and Retention Reports
The `aae.llm` module SHALL provide `sanitize_ab_payload` and `sanitize_retention_payload` to strip all unexpected or raw-row keys and forward only aggregate analytics metadata, counts, rates, test statistics, p-values, and warning flags.

#### Scenario: Unexpected raw keys are stripped from A/B payload
- **WHEN** a caller passes an A/B report dict containing extra keys such as `raw_rows`, `user_ids`, or `emails` to `sanitize_ab_payload`
- **THEN** the returned dict excludes all non-allowlisted keys while keeping experiment metadata, SRM status/stats, test metrics, and flags

#### Scenario: Unexpected raw keys are stripped from retention payload
- **WHEN** a caller passes a retention report dict containing extra keys such as `raw_rows` or `users` to `sanitize_retention_payload`
- **THEN** the returned dict excludes all non-allowlisted keys while keeping `source_name`, `total_users`, `overall_windows`, and `cohorts`

### Requirement: Privacy-Gated A/B and Retention Summarization
The `LLMGateway` SHALL expose `generate_ab_summary` and `generate_retention_summary`, enforcing `allow_external=False` gating, recording structured `UsageRecord` audit metadata, and returning deterministic fallback summaries (`build_deterministic_ab_summary` / `build_deterministic_retention_summary`) when the provider is disabled, blocked, errors, or times out.

#### Scenario: External provider is blocked by default for A/B summary
- **WHEN** `generate_ab_summary` is called with an external provider and `allow_external=False`
- **THEN** the provider is not invoked, `used_fallback` is `True`, and the summary is built deterministically from the sanitized A/B report

#### Scenario: Local provider receives only sanitized retention payload
- **WHEN** `generate_retention_summary` is called with a local provider and a retention dict containing extra sensitive keys
- **THEN** the provider receives only allowlisted aggregate fields and `used_fallback` is `False` on success

### Requirement: Multi-Provider Registry and Factory
The LLM Gateway SHALL expose a `ProviderRegistry` and factory supporting `ollama`, `lm_studio`, `openai`, `anthropic`, `gemini`, `openrouter`, and `custom_openai` with typed `ProviderCapabilities` and dynamic model discovery without hard-coded model lock-in.

#### Scenario: List supported providers
- **WHEN** a client requests `/api/v1/llm/providers`
- **THEN** all 7 providers are returned with capabilities, allowed endpoints, and `api_key_configured` without exposing any secret key values.

### Requirement: Explicit External Consent and Sanitization Policy
External cloud providers SHALL be blocked by default across planning, research, Text-to-SQL, synthesis, and summary endpoints unless `allow_external` is explicitly enabled and payloads are sanitized.

#### Scenario: External provider blocked without consent
- **WHEN** an external provider is configured and `allow_external` is `false`
- **THEN** the gateway returns a deterministic fallback or policy block reason without issuing an outbound HTTP request.

### Requirement: Server-Side Secret Handling and SSRF Protection
API keys SHALL remain strictly server-side and never appear in API responses, SSE events, browser storage, or logs. Custom endpoints SHALL be validated against an allowlist with HTTP redirect following disabled.

#### Scenario: Disallowed endpoint rejected
- **WHEN** a client attempts to configure an unapproved or metadata endpoint URL
- **THEN** validation rejects it with an `ssrf_blocked` error and no outbound request is sent.

### Requirement: Honest Usage and Cost Tracking
`UsageRecord` SHALL track tokens, TTFT, total latency, LLM call count, synthesis mode, fallback reason, verification status, and estimated cost, flagging unknown pricing or usage honestly so the UI displays `N/A`.

#### Scenario: Unknown model pricing
- **WHEN** a provider does not return cost metadata and no tariff is configured for the model
- **THEN** `cost_known` is `false` and the UI displays `N/A` instead of `$0.00`.
