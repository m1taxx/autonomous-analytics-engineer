# Design: MCP Resource Limits

## Scope & Constraints
- Preserve backwards compatibility for `create_mcp_server(allowed_roots=...)` and all 5 tool signatures.
- Keep `src/aae/data/`, `src/aae/analytics/`, `src/aae/validation/`, `src/aae/sql/`, and `frontend/` untouched.

## Defaults
- `DEFAULT_MAX_RESPONSE_BYTES = 1_048_576` (1 MiB serialized UTF-8 JSON)
- `DEFAULT_MAX_TABLE_ROWS = 200_000`
- `DEFAULT_MAX_SQL_LENGTH = 20_000`

## Helpers
- `_validate_positive_int(value, name)`: shared validator rejecting `bool`, non-`int`, and `<= 0`.
- `_enforce_response_size(payload, *, max_response_bytes, tool_name)`: serializes compact UTF-8 JSON (`allow_nan=False`) and raises a clear `ValueError` if `len(encoded) > max_response_bytes`.
- `_enforce_table_row_limit(table, *, max_table_rows, tool_name)`: raises a clear `ValueError` if `len(table.rows) > max_table_rows`.
