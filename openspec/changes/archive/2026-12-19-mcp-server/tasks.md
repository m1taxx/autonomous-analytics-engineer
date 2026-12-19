## 1. Packaging & CI
- [x] 1.1 Add optional `mcp` extra to `pyproject.toml` (`mcp>=1.0`)
- [x] 1.2 Update `.github/workflows/ci.yml` to install `.[api,orchestrator,viz,mcp,dev]`

## 2. MCP Server Package
- [x] 2.1 Create `src/aae/mcp/server.py` with `resolve_allowed_path`, strict JSON normalization, and `create_mcp_server` registering all 5 read-only tools over `stdio`
- [x] 2.2 Create `src/aae/mcp/__init__.py` exporting public API

## 3. Verification
- [x] 3.1 Add `tests/unit/test_mcp.py` covering empty `allowed_roots`, path traversal, symlink escape, missing files, invalid params, SQL limits/mutations, strict JSON, and 5-tool registration
- [x] 3.2 Run `ruff check .` and `pytest -q` and confirm all checks pass
