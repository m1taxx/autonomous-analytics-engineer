# Design: FastAPI REST API (`fastapi-api`)

## Architecture
- `src/aae/api/app.py`: Application factory `create_app(max_upload_bytes=DEFAULT_MAX_UPLOAD_BYTES)` plus default module-level `app = create_app()`. Keeps routing thin and delegates all computation to existing `aae` modules.
- `src/aae/api/helpers.py`: Upload validation (extension check, safe basename, size cap), temporary file context manager (always unlinked on exit), query/form list parsers (`flag_cols`, `prop_metrics`, `cont_metrics`), and optional summary helper reusing `LLMGateway` / `OllamaProvider` (local-only, fallback-safe).
- `src/aae/api/__init__.py`: Exports `app` and `create_app`.

## Security & Boundaries
- Uploaded files are written to an isolated `tempfile.TemporaryDirectory` using only a sanitized suffix (`.csv` or `.xlsx`) — never the user-supplied filename path.
- File size is enforced incrementally while reading chunks (`413 Payload Too Large` on overflow).
- `/api/v1/sql` is intentionally omitted in v1 to avoid exposing local filesystem database paths over HTTP.
- `POST /api/v1/validate` returns HTTP `200` with the full `SchemaValidationReport` JSON (`is_valid: true/false`) so clients distinguish schema violations from malformed HTTP requests (`400`/`422`).
- Existing `reporting` dict builders (`profile_to_dict`, `validation_report_to_dict`, `ab_report_to_dict`, `retention_to_dict`) are reused verbatim, preserving `None` as JSON `null` and all warning flags.
