"""Optional DuckDB + Parquet analytical warehouse with strict isolation."""

from aae.warehouse.engine import (
    WarehouseDependencyError,
    WarehouseQueryResult,
    WarehouseSession,
    WarehouseTimeoutError,
    get_warehouse_status,
    is_duckdb_available,
    is_parquet_available,
    load_parquet_rows,
)

__all__ = [
    "WarehouseDependencyError",
    "WarehouseQueryResult",
    "WarehouseSession",
    "WarehouseTimeoutError",
    "get_warehouse_status",
    "is_duckdb_available",
    "is_parquet_available",
    "load_parquet_rows",
]
