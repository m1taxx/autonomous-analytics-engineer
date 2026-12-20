# Security Policy & Threat Model

AAE `v1.0.0` is designed for **local and self-hosted analytical workflows** with defense-in-depth defaults.

## Implemented Controls

- **Read-only SQL Engine (`src/aae/sql/`)**:
  - Lexical validator (`validate_read_only_sql`) blocks DDL/DML mutations, multi-statement injection, and dangerous functions (e.g., `load_extension`, `dblink_*`).
  - Handles `E'...'` strings, dollar-quoted strings, nested block comments, and quoted identifiers.
  - Enforces SQLite `mode=ro` + `PRAGMA query_only = ON`, PostgreSQL read-only transactions, row limits, and timeouts.
  - REST API (`POST /api/v1/sql`) is **deny-by-default**: only opaque database aliases configured in `AAE_ALLOWED_DBS` are reachable (no raw filesystem paths over HTTP).
- **LLM Gateway Privacy (`src/aae/llm/`)**:
  - Allowlist-only payload sanitizers strip raw rows and unexpected fields before any model call.
  - Obvious emails, phone numbers, and local filesystem paths are redacted (`[redacted-email]`, `[redacted-phone]`, path basename).
  - External providers are blocked unless `allow_external=True`; `DisabledProvider` and unreachable endpoints fall back deterministically.
- **Upload & MCP Resource Limits**:
  - Upload streaming enforces extension allowlist (`.csv`, `.xlsx`) and size limit (`DEFAULT_MAX_UPLOAD_BYTES = 25 MiB`).
  - MCP server enforces `allowed_roots` containment, `DEFAULT_MAX_FILE_BYTES = 25 MiB`, `DEFAULT_MAX_RESPONSE_BYTES = 1 MiB`, `DEFAULT_MAX_TABLE_ROWS = 200,000`, `DEFAULT_MAX_SQL_ROWS = 500`, `DEFAULT_MAX_SQL_LENGTH = 20,000`, and `DEFAULT_SQL_TIMEOUT_S = 10.0s`.
- **Frontend & Export Safety**:
  - Zero external CDN scripts; Manrope font and optical glass assets are self-hosted.
  - Markdown table cells escape pipes, line breaks, and HTML characters.
  - Printable PDF export (`buildPrintableReportHtml`) escapes all HTML entities prior to rendering in an isolated print frame.
- **Container Hardening (`Dockerfile`, `docker-compose.yml`)**:
  - Multi-stage build, non-root `aae` user, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges:true`, loopback binding (`127.0.0.1:8000:8000`), and CPU/RAM caps.

## Known Limitations (Non-Guarantees)

- **Authentication & TLS**: AAE does not include built-in auth/RBAC; place behind a reverse proxy with authentication and TLS before exposing beyond localhost.
- **Lexical SQL validator**: Not a full dialect parser; always rely on read-only DB transactions and least-privilege DB roles.
- **Regex PII redaction**: Cannot guarantee removal of arbitrary person names or free-text secrets; review datasets before enabling external LLM providers.
- **OS sandboxing**: MCP `allowed_roots` and resource caps do not replace container or OS-level isolation.
- **Browser storage**: Workspace history lives in unencrypted browser `localStorage` on the user's device.

## Reporting Vulnerabilities

Open a private GitHub Security Advisory on `m1taxx/autonomous-analytics-engineer` rather than posting exploit details in public issues.
