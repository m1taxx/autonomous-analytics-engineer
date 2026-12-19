## ADDED Requirements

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
