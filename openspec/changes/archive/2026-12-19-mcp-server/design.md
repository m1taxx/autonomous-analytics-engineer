# Design: MCP Server (`mcp-server`)

## Architecture
- `src/aae/mcp/server.py`:
  - `resolve_allowed_path`: canonicalizes both candidate path and every root using `Path.resolve(strict=True)` (catching missing files cleanly), rejects empty `allowed_roots`, verifies `resolved.is_relative_to(root)` so `..` traversal, symlinks, and Windows junctions pointing outside an allowed root are blocked, checks extension allowlist, verifies `is_file()`, and enforces `max_file_bytes`.
  - `_strict_json_safe`: recursively replaces non-finite floats (`NaN`/`Inf`) with `None` and coerces plain scalars/tuples so all MCP responses pass `json.dumps(..., allow_nan=False)`.
  - `create_mcp_server`: registers the 5 deterministic tools (`profile_dataset`, `validate_dataset`, `evaluate_ab`, `compute_retention`, `query_sqlite_readonly`) on the official MCP SDK server (`stdio` transport only).
  - SQL tool enforces `validate_read_only_sql`, `SQLiteReadOnlyEngine.from_file` (`mode=ro` + `PRAGMA query_only = ON`), `1 <= max_rows <= max_sql_rows`, and `timeout_s = sql_timeout_s`.
- `src/aae/mcp/__init__.py`: exports `create_mcp_server`, `resolve_allowed_path`, and `DEFAULT_MAX_FILE_BYTES`.

## Security & Compatibility
- Core CLI, API, orchestrator, and visualization modules remain unaffected if `mcp` is not installed.
- No automatic calls to `LLMGateway` or external providers from MCP tools.
- Deny-by-default: omitting or passing empty `allowed_roots` blocks every file and DB operation.
