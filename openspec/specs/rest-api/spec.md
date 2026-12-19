# rest-api Specification

## Purpose

TBD - created by archiving change fastapi-api. Update Purpose after archive.

## Requirements

### Requirement: Health Endpoint
The REST API SHALL expose `GET /health` returning HTTP `200` with JSON status `"ok"` and package version metadata.

#### Scenario: Health check succeeds
- **WHEN** a client sends `GET /health`
- **THEN** the response status is `200` and the JSON body contains `"status": "ok"` and `"version"`.

### Requirement: Dataset Profiling Endpoint
The REST API SHALL expose `POST /api/v1/profile` accepting a `.csv` or `.xlsx` multipart file upload (with optional `sheet` and `summarize` form fields) and returning the deterministic `profile_to_dict` JSON payload (plus optional `"summary"` block when `summarize=true`).

#### Scenario: CSV profiling succeeds
- **WHEN** a client uploads a valid `.csv` file to `POST /api/v1/profile`
- **THEN** the response status is `200` and contains `info`, `columns`, `duplicate_rows`, and `issues`.

### Requirement: Schema Validation Endpoint
The REST API SHALL expose `POST /api/v1/validate` accepting a `.csv` or `.xlsx` upload and a JSON `schema_json` form field, returning HTTP `200` with the full `validation_report_to_dict` JSON payload for both valid and invalid datasets.

#### Scenario: Schema violations are returned cleanly
- **WHEN** an uploaded dataset violates the supplied JSON schema
- **THEN** the response status is `200`, `is_valid` is `false`, and `violations` contains the detected rule violations.

#### Scenario: Malformed schema JSON is rejected
- **WHEN** `schema_json` is not valid JSON or fails `schema_from_dict` validation
- **THEN** the response status is `400` with a JSON `detail` error message.

### Requirement: A/B and Retention Endpoints
The REST API SHALL expose `POST /api/v1/ab` and `POST /api/v1/retention` accepting `.csv`/`.xlsx` uploads and reusing deterministic `aae.analytics` and `aae.reporting` calculations with optional `summarize` support.

#### Scenario: A/B evaluation returns deterministic JSON report
- **WHEN** a client posts a valid experiment CSV with `group_col`, `control`, `treatment`, and metrics to `POST /api/v1/ab`
- **THEN** the response status is `200` and contains `srm`, `proportion_tests`, `continuous_tests`, and `flags`.

#### Scenario: Retention evaluation returns deterministic JSON report
- **WHEN** a client posts a valid retention CSV with `flag_cols` (or `user_col`, `cohort_col`, `activity_col`, `windows`) to `POST /api/v1/retention`
- **THEN** the response status is `200` and contains `overall_windows` and `cohorts`.

### Requirement: Upload Safety Boundaries
The REST API SHALL restrict uploaded files to `.csv` and `.xlsx` extensions, store uploads only inside temporary directories using sanitized suffixes, and enforce a configurable maximum byte size returning HTTP `413` when exceeded.

#### Scenario: Unsupported file extension is rejected
- **WHEN** a client uploads a `.txt` or `.db` file
- **THEN** the response status is `400` with a clear `detail` message.

#### Scenario: Oversized upload is rejected
- **WHEN** an uploaded file exceeds `max_upload_bytes`
- **THEN** the response status is `413` with a clear `detail` message.
