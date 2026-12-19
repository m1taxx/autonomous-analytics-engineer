# mcp-server Specification

## Purpose

TBD - created by archiving change mcp-server. Update Purpose after archive.

## Requirements

### Requirement: Deny-by-Default Canonical Filesystem Containment
The MCP server SHALL reject all file and database accesses when `allowed_roots` is empty and SHALL validate every candidate path using `Path.resolve()` containment (`is_relative_to`) to block relative traversal, symlinks, and Windows junctions targeting outside allowed roots.

#### Scenario: Empty allowed_roots denies access
- **WHEN** `resolve_allowed_path` is called with an empty `allowed_roots` sequence
- **THEN** a `PermissionError` is raised before opening the file.

#### Scenario: Traversal or symlink escape is blocked
- **WHEN** a candidate path uses `..` or a symlink resolving outside `allowed_roots`
- **THEN** a `PermissionError` is raised and the target file is not read.

### Requirement: Five Deterministic Read-Only MCP Tools
The MCP server SHALL register `profile_dataset`, `validate_dataset`, `evaluate_ab`, `compute_retention`, and `query_sqlite_readonly` over `stdio` transport, delegating all computation to existing AAE modules with zero automatic LLM calls.

#### Scenario: All five tools are registered
- **WHEN** `create_mcp_server(allowed_roots=[tmp_path])` is called
- **THEN** the server exposes all five named tools.

### Requirement: Bounded Read-Only SQL & Strict JSON Responses
`query_sqlite_readonly` SHALL enforce read-only SQLite execution (`mode=ro`, `PRAGMA query_only = ON`, `validate_read_only_sql`), row limits, and timeouts, and every MCP tool response SHALL serialize cleanly under strict JSON (`allow_nan=False`).

#### Scenario: Mutating SQL and excessive row limits are rejected
- **WHEN** `query_sqlite_readonly` receives a `DELETE` statement or `max_rows` above the server cap
- **THEN** an error is raised and the database remains unmodified.
