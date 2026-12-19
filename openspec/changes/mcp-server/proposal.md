# Proposal: MCP Server (`mcp-server`)

## Why
AAE already exposes its deterministic analytics core through Python, CLI (`aae`), FastAPI (`aae.api`), LangGraph (`aae.orchestrator`), and Plotly (`aae.viz`). Adding an optional, strictly scoped Model Context Protocol (MCP) server over `stdio` allows external AI assistants to call AAE's deterministic tools directly without bypassing filesystem, SQL, or privacy boundaries.

## What Changes
- Add optional `[project.optional-dependencies].mcp` in `pyproject.toml` (`mcp>=1.0`).
- Add `src/aae/mcp/` (`server.py`, `__init__.py`):
  - `resolve_allowed_path(raw_path, allowed_roots, *, allowed_extensions=..., max_file_bytes=...)` enforcing deny-by-default (`allowed_roots` empty → reject), `Path.resolve()` canonical checks, symlink/Windows junction containment, allowed extensions, existence, and file size cap.
  - `create_mcp_server(allowed_roots=(), *, max_file_bytes=..., max_sql_rows=..., sql_timeout_s=...)` exposing 5 read-only deterministic tools over `stdio`:
    1. `profile_dataset`
    2. `validate_dataset`
    3. `evaluate_ab`
    4. `compute_retention`
    5. `query_sqlite_readonly`
  - Strict JSON-safe serialization (no `NaN`/`Inf`) and bounded SQL response row caps.
  - Zero automatic LLM calls inside MCP tools.
- Update `.github/workflows/ci.yml` to install `.[api,orchestrator,viz,mcp,dev]`.
- Add `tests/unit/test_mcp.py` covering empty `allowed_roots`, traversal/symlink escape, missing files, invalid tool params, SQL row limit/mutations, strict JSON (`allow_nan=False`), and registration of all 5 tools.
- Out of scope: HTTP/remote MCP, arbitrary code/shell execution, database writes, unrestricted filesystem access, multi-user mode.
