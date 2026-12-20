"""Optional stdio MCP server interface for Autonomous Analytics Engineer."""

from aae.mcp.server import (
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_MAX_RESPONSE_BYTES,
    DEFAULT_MAX_SQL_LENGTH,
    DEFAULT_MAX_SQL_ROWS,
    DEFAULT_MAX_TABLE_ROWS,
    create_mcp_server,
    resolve_allowed_path,
)

__all__ = [
    "DEFAULT_MAX_FILE_BYTES",
    "DEFAULT_MAX_RESPONSE_BYTES",
    "DEFAULT_MAX_SQL_LENGTH",
    "DEFAULT_MAX_SQL_ROWS",
    "DEFAULT_MAX_TABLE_ROWS",
    "create_mcp_server",
    "resolve_allowed_path",
]
