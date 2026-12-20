# mcp-resource-limits Specification

## Purpose

Bound successful MCP tool payloads, loaded analytics table rows and SQL query length, while maintaining strict JSON compatibility. These are application-level checks, not OS process memory or MCP wire-size limits.

## Requirements

### Requirement: Serialized Tool Payload Size Cap
All 5 MCP tools SHALL enforce `max_response_bytes` (default 1 MiB UTF-8 compact JSON) before returning a response and raise a descriptive error when exceeded.

#### Scenario: Response exceeds max_response_bytes
- **WHEN** an MCP tool produces a serialized JSON payload larger than `max_response_bytes`
- **THEN** the tool raises a `ValueError` naming the tool, actual byte size, and limit with guidance to narrow the request.

### Requirement: Row Count and SQL Length Limits
The MCP server SHALL enforce `max_table_rows` (default 200,000) on loaded analytics tables and `max_sql_length` (default 20,000 characters) on SQL query strings, while validating limit configuration at server creation time.

#### Scenario: Dataset or SQL query exceeds configured limits
- **WHEN** a loaded dataset exceeds `max_table_rows` or a SQL string exceeds `max_sql_length`
- **THEN** the tool raises a descriptive `ValueError` before performing expensive computation or query execution.

### Requirement: Strict JSON Handling for Binary Values
The MCP server SHALL serialize `bytes` values safely as hex strings so SQLite `BLOB` cells never break strict JSON output.

#### Scenario: BLOB value in query result
- **WHEN** `_strict_json_safe` encounters a `bytes` object
- **THEN** it returns a `"0x..."` hex string that serializes cleanly with `allow_nan=False`.
