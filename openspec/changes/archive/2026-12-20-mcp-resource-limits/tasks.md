# Tasks: MCP Resource Limits

- [x] 1. Add `DEFAULT_MAX_RESPONSE_BYTES`, `DEFAULT_MAX_TABLE_ROWS`, `DEFAULT_MAX_SQL_LENGTH`, limit validators, `_enforce_response_size`, `_enforce_table_row_limit`, and `bytes` hex encoding in `src/aae/mcp/`.
- [x] 2. Enforce new limits across all 5 MCP tools in `create_mcp_server(...)`.
- [x] 3. Add unit tests in `tests/unit/test_mcp.py` covering config validation, overflow errors, row/SQL caps, and `bytes` serialization.
- [x] 4. Run `ruff check .` and `pytest -q`.
- [x] 5. Archive OpenSpec change `mcp-resource-limits` and update `README.md`.
