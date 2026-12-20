# Proposal: MCP Resource Limits

## Why
The `stdio` MCP server currently restricts file paths, file bytes, SQL row count, and SQL timeout, but does not enforce a global serialized JSON response-size cap, an in-memory row cap for analytics tools, or a SQL query string length limit. Large datasets or wide SQL results can exhaust client context or process memory.

## What Changes
- Add configurable `max_response_bytes` (default 1 MiB), `max_table_rows` (default 200,000), and `max_sql_length` (default 20,000 chars) parameters to `create_mcp_server(...)`.
- Enforce strict UTF-8 JSON serialized response-size checks across all 5 MCP tools with actionable `ValueError` messages on overflow.
- Enforce `max_table_rows` before validation, A/B testing, and retention computation, and `max_sql_length` before SQL execution.
- Convert `bytes` values safely to hex strings in `_strict_json_safe` so SQLite `BLOB` cells remain strict JSON.
- Add unit tests covering limit validation and overflow handling, archive the OpenSpec change, and update `README.md`.
