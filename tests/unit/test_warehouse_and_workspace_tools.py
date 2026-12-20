"""Unit and API tests for isolated warehouse SQL and Data Analyst workspace tools."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aae.agent.handlers import TOOL_HANDLERS
from aae.agent.tools import validate_tool_call
from aae.analytics import AnalyticsTable
from aae.analytics.workspace_tools import (
    analyze_time_series,
    compare_segments,
    compute_correlation_matrix,
    compute_distribution,
    filter_rows,
    group_aggregate,
    simple_linear_regression,
)
from aae.api import create_app
from aae.api.helpers import validate_upload_extension
from aae.sql.models import SQLValidationError
from aae.sql.validator import validate_read_only_sql
from aae.warehouse import (
    WarehouseDependencyError,
    WarehouseSession,
    WarehouseTimeoutError,
    get_warehouse_status,
    is_duckdb_available,
    is_parquet_available,
    load_parquet_rows,
)


def _sample_tables() -> tuple[AnalyticsTable, AnalyticsTable]:
    players = AnalyticsTable(
        columns=("user_id", "variant", "country", "sessions", "spend"),
        rows=(
            {
                "user_id": 1,
                "variant": "gate_30",
                "country": "US",
                "sessions": 2,
                "spend": 10.0,
            },
            {
                "user_id": 2,
                "variant": "gate_30",
                "country": "US",
                "sessions": 4,
                "spend": 20.0,
            },
            {
                "user_id": 3,
                "variant": "gate_40",
                "country": "EU",
                "sessions": 6,
                "spend": 30.0,
            },
            {
                "user_id": 4,
                "variant": "gate_40",
                "country": "EU",
                "sessions": 8,
                "spend": 40.0,
            },
        ),
    )
    events = AnalyticsTable(
        columns=("user_id", "event_date", "retention_1"),
        rows=(
            {"user_id": 1, "event_date": "2026-12-01", "retention_1": 1},
            {"user_id": 2, "event_date": "2026-12-02", "retention_1": 0},
            {"user_id": 3, "event_date": "2026-12-03", "retention_1": 1},
            {"user_id": 4, "event_date": "2026-12-04", "retention_1": 1},
        ),
    )
    return players, events


def test_parquet_upload_extension_allowed() -> None:
    assert validate_upload_extension("events.parquet") == ".parquet"
    assert validate_upload_extension("players.csv") == ".csv"
    assert validate_upload_extension("users.xlsx") == ".xlsx"


def test_warehouse_multitable_join_group_and_window() -> None:
    players, events = _sample_tables()
    session = WarehouseSession({"players.csv": players, "events.parquet": events})

    joined = session.query(
        """
        SELECT p.variant,
               COUNT(*) AS users,
               AVG(e.retention_1) AS d1_rate,
               SUM(p.spend) AS total_spend
        FROM players p
        JOIN events e ON p.user_id = e.user_id
        GROUP BY p.variant
        ORDER BY p.variant
        """
    )
    assert joined.engine in {"duckdb", "sqlite"}
    assert joined.row_count == 2
    assert joined.rows[0]["variant"] == "gate_30"
    assert joined.rows[0]["d1_rate"] == pytest.approx(0.5)
    assert joined.rows[1]["variant"] == "gate_40"
    assert joined.rows[1]["d1_rate"] == pytest.approx(1.0)

    windowed = session.query(
        """
        SELECT user_id, spend,
               SUM(spend) OVER (ORDER BY user_id) AS running_spend
        FROM players
        ORDER BY user_id
        """
    )
    assert windowed.row_count == 4
    assert windowed.rows[-1]["running_spend"] == pytest.approx(100.0)


@pytest.mark.parametrize(
    "bad_sql",
    [
        "SELECT * FROM read_parquet('/etc/passwd')",
        "SELECT * FROM read_csv_auto('secret.csv')",
        "SELECT * FROM glob('/tmp/*')",
        "SELECT http_get('https://example.com')",
        "SELECT current_setting('enable_external_access')",
        "INSTALL httpfs",
        "LOAD httpfs",
        "COPY players TO 'out.csv'",
        "ATTACH 'other.db' AS other",
        "EXPORT DATABASE 'dump'",
    ],
)
def test_sql_guard_blocks_duckdb_external_access(bad_sql: str) -> None:
    with pytest.raises(SQLValidationError):
        validate_read_only_sql(bad_sql)


def test_warehouse_timeout_validation_and_enforcement() -> None:
    players, _ = _sample_tables()
    session = WarehouseSession({"players": players})
    with pytest.raises(ValueError, match="timeout_s"):
        session.query("SELECT * FROM players", timeout_s=0)

    heavy_sql = (
        "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM cnt "
        "WHERE x < 50000000) SELECT SUM(x) FROM cnt"
    )
    if session.engine == "sqlite":
        with pytest.raises(WarehouseTimeoutError):
            session.query(heavy_sql, timeout_s=0.05)


@pytest.mark.skipif(
    not (is_duckdb_available() and is_parquet_available()),
    reason="Optional .[warehouse] dependencies (duckdb, pyarrow) not installed.",
)
def test_real_duckdb_and_parquet_roundtrip(tmp_path: Path) -> None:
    import pyarrow as pa  # type: ignore[import-not-found]
    import pyarrow.parquet as pq  # type: ignore[import-not-found]

    parquet_path = tmp_path / "events.parquet"
    pq.write_table(
        pa.table(
            {
                "user_id": [1, 2, 3, 4],
                "retention_1": [1, 0, 1, 1],
            }
        ),
        str(parquet_path),
    )

    cols, rows = load_parquet_rows(parquet_path)
    assert cols == ("user_id", "retention_1")
    assert len(rows) == 4

    players, _ = _sample_tables()
    events = AnalyticsTable(columns=cols, rows=rows)
    session = WarehouseSession(
        {"players.csv": players, "events.parquet": events},
        prefer_duckdb=True,
    )
    assert session.engine == "duckdb"
    res = session.query(
        "SELECT p.variant, AVG(e.retention_1) AS d1_rate "
        "FROM players p JOIN events e ON p.user_id = e.user_id "
        "GROUP BY p.variant ORDER BY p.variant"
    )
    assert res.engine == "duckdb"
    assert res.row_count == 2
    assert res.rows[0]["d1_rate"] == pytest.approx(0.5)


def test_parquet_loader_reports_optional_dependency_when_absent() -> None:
    status = get_warehouse_status()
    assert "default_engine" in status
    assert "csv" in status["supported_formats"]
    if not is_parquet_available():
        with pytest.raises(WarehouseDependencyError, match="\\[warehouse\\]"):
            load_parquet_rows(Path("missing.parquet"))


def test_workspace_analyst_tools_ground_truth() -> None:
    players, events = _sample_tables()

    filtered = filter_rows(players, column="country", op="eq", value="US")
    assert filtered["total_matched"] == 2

    grouped = group_aggregate(players, group_by="variant", metric="spend", agg="sum")
    assert grouped["total_groups"] == 2
    assert grouped["groups"][0]["group"] == "gate_40"
    assert grouped["groups"][0]["value"] == pytest.approx(70.0)

    dist = compute_distribution(players, column="spend", bins=4)
    assert dist["count"] == 4
    assert dist["mean"] == pytest.approx(25.0)
    assert len(dist["bins"]) == 4

    corr = compute_correlation_matrix(players, numeric_columns=["sessions", "spend"])
    assert corr["matrix"]["sessions"]["spend"] == pytest.approx(1.0)

    segs = compare_segments(players, segment_column="variant", metric_column="spend")
    assert segs["overall_mean"] == pytest.approx(25.0)
    assert len(segs["segments"]) == 2

    reg = simple_linear_regression(players, x_column="sessions", y_column="spend")
    assert reg["slope"] == pytest.approx(5.0)
    assert reg["intercept"] == pytest.approx(0.0)
    assert reg["r_squared"] == pytest.approx(1.0)

    ts = analyze_time_series(
        events, time_column="event_date", metric_column="retention_1"
    )
    assert ts["periods"] == 4
    assert ts["trend"] == "flat"


def test_agent_registry_validates_new_tools_and_handlers() -> None:
    call, err = validate_tool_call(
        "linear_regression", {"x_column": "sessions", "y_column": "spend"}
    )
    assert err is None
    assert call is not None
    players, events = _sample_tables()
    ctx: dict = {"warehouse_tables": {"players": players, "events": events}}
    summary = TOOL_HANDLERS["linear_regression"](players, call.params, ctx)
    assert "slope=5.0000" in summary

    sql_call, sql_err = validate_tool_call(
        "sql_query",
        {"sql": "SELECT COUNT(*) AS n FROM players JOIN events USING (user_id)"},
    )
    assert sql_err is None
    assert sql_call is not None
    sql_summary = TOOL_HANDLERS["sql_query"](players, sql_call.params, ctx)
    assert "returning 1 row(s)" in sql_summary


def test_api_warehouse_and_workspace_endpoints() -> None:
    players, events = _sample_tables()
    client = TestClient(create_app())

    status_resp = client.get("/api/v1/warehouse/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["default_engine"] in {"duckdb", "sqlite"}

    players_payload = {
        "name": "players.csv",
        "columns": list(players.columns),
        "rows": list(players.rows),
    }
    events_payload = {
        "name": "events.parquet",
        "columns": list(events.columns),
        "rows": list(events.rows),
    }
    query_resp = client.post(
        "/api/v1/warehouse/query",
        json={
            "datasets": [players_payload, events_payload],
            "sql": (
                "SELECT p.variant, COUNT(*) AS n FROM players p "
                "JOIN events e ON p.user_id = e.user_id "
                "GROUP BY p.variant ORDER BY p.variant"
            ),
            "timeout_s": 5.0,
        },
    )
    assert query_resp.status_code == 200
    assert query_resp.json()["row_count"] == 2

    blocked_resp = client.post(
        "/api/v1/warehouse/query",
        json={
            "datasets": [players_payload],
            "sql": "SELECT * FROM read_parquet('/etc/passwd')",
        },
    )
    assert blocked_resp.status_code == 400

    tool_resp = client.post(
        "/api/v1/workspace/tools",
        json={
            "tool": "linear_regression",
            "columns": list(players.columns),
            "rows": list(players.rows),
            "params": {"x_column": "sessions", "y_column": "spend"},
        },
    )
    assert tool_resp.status_code == 200
    assert tool_resp.json()["result"]["slope"] == pytest.approx(5.0)


def test_agent_stream_multitable_join_e2e() -> None:
    client = TestClient(create_app())
    players_csv = (
        b"user_id,variant,spend\n"
        b"1,gate_30,10\n"
        b"2,gate_30,20\n"
        b"3,gate_40,30\n"
        b"4,gate_40,40\n"
    )
    events_csv = (
        b"user_id,retention_1\n"
        b"1,1\n"
        b"2,0\n"
        b"3,1\n"
        b"4,1\n"
    )

    resp = client.post(
        "/api/v1/agent/stream",
        files=[
            ("file", ("players.csv", players_csv, "text/csv")),
            ("extra_files", ("events.csv", events_csv, "text/csv")),
        ],
        data={
            "message": "Join players and events on user_id",
            "use_llm": "false",
        },
    )
    assert resp.status_code == 200
    body = resp.text
    assert '"tool": "sql_query"' in body
    assert '"status": "ok"' in body
    assert "4 row(s)" in body or "4**" in body
