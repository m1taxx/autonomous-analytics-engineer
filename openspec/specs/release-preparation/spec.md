# release-preparation Specification

## Purpose

TBD - created by archiving change release-preparation. Update Purpose after archive.

## Requirements

### Requirement: End-to-End SQL Editor and AI Insights Verification
The test suite SHALL verify the allowlisted read-only SQL API (`GET /api/v1/sql/databases`, `POST /api/v1/sql`), deny-by-default isolation, and AI Insights deterministic fallback and provider integration offline in `tests/e2e/`.

#### Scenario: Allowlisted SQLite query and security boundaries
- **WHEN** the API is started with an allowlisted SQLite database alias
- **THEN** `GET /api/v1/sql/databases` exposes only aliases without filesystem paths, `POST /api/v1/sql` returns expected ground-truth rows, unknown aliases return HTTP `403`, and write queries return HTTP `400`.

#### Scenario: Deterministic AI Insights fallback and mocked provider
- **WHEN** `POST /api/v1/profile` is called with `summarize=true`
- **THEN** without a configured Ollama URL it returns `used_fallback: true` with non-empty deterministic text, and with a mocked provider it returns `used_fallback: false` and the provider summary.

### Requirement: Native ARM64 Docker CI with Caching and Concurrency
The GitHub Actions CI workflow SHALL cancel superseded runs on the same ref, build `linux/arm64` natively on `ubuntu-24.04-arm` without QEMU, and cache Docker layers via GitHub Actions cache (`type=gha`).

#### Scenario: Workflow structure validation
- **WHEN** `.github/workflows/ci.yml` is inspected
- **THEN** top-level `concurrency` cancellation is enabled, `docker-arm64` runs on `ubuntu-24.04-arm` without QEMU setup, and both Docker jobs configure scoped `type=gha` build caches.

### Requirement: Synchronized Beta Release Versioning and Documentation
The Python package, FastAPI `/health` endpoint, frontend package metadata, `CHANGELOG.md`, and `README.md` SHALL reflect the `v0.2.0-beta` release consistently.

#### Scenario: Package and documentation alignment
- **WHEN** release files are inspected
- **THEN** Python reports `0.2.0b0`, frontend reports `0.2.0-beta`, `CHANGELOG.md` documents `v0.2.0-beta` and `v0.1.0-beta`, and `README.md` records current checks and known limitations.
