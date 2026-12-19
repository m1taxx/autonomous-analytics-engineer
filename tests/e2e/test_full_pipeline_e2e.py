"""Autonomous end-to-end tests across CLI, API, Plotly, LangGraph, and MCP stdio."""

import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from aae.api import create_app
from aae.cli import main as cli_main
from aae.llm import DisabledProvider
from aae.orchestrator import run_analytics_workflow
from aae.viz import build_missingness_chart, render_figure_html

CSV_CONTENT = (
    "user_id,version,retention_1,retention_7,score\n"
    "1,control,1,1,10.0\n"
    "2,control,1,0,20.0\n"
    "3,control,1,0,30.0\n"
    "4,control,0,0,40.0\n"
    "5,control,0,0,\n"
    "6,treatment,1,1,15.0\n"
    "7,treatment,1,1,25.0\n"
    "8,treatment,1,0,35.0\n"
    "9,treatment,1,0,45.0\n"
    "10,treatment,0,0,55.0\n"
)

VALID_SCHEMA: dict[str, Any] = {
    "name": "synthetic_ab",
    "strict_columns": True,
    "columns": [
        {"name": "user_id", "dtype": "int", "nullable": False, "unique": True},
        {
            "name": "version",
            "dtype": "str",
            "nullable": False,
            "allowed_values": ["control", "treatment"],
        },
        {
            "name": "retention_1",
            "dtype": "int",
            "nullable": False,
            "allowed_values": [0, 1],
        },
        {
            "name": "retention_7",
            "dtype": "int",
            "nullable": False,
            "allowed_values": [0, 1],
        },
        {"name": "score", "dtype": "float", "nullable": True, "min_value": 0.0},
    ],
}

INVALID_SCHEMA: dict[str, Any] = {
    "name": "strict_no_nulls",
    "strict_columns": True,
    "columns": [
        {"name": "user_id", "dtype": "int", "nullable": False, "unique": True},
        {"name": "version", "dtype": "str", "nullable": False},
        {"name": "retention_1", "dtype": "int", "nullable": False},
        {"name": "retention_7", "dtype": "int", "nullable": False},
        {"name": "score", "dtype": "float", "nullable": False},
    ],
}


def _create_synthetic_assets(base_dir: Path) -> tuple[Path, Path, Path, Path]:
    csv_path = base_dir / "synthetic.csv"
    csv_path.write_text(CSV_CONTENT, encoding="utf-8")

    schema_path = base_dir / "valid_schema.json"
    schema_path.write_text(json.dumps(VALID_SCHEMA), encoding="utf-8")

    bad_schema_path = base_dir / "invalid_schema.json"
    bad_schema_path.write_text(json.dumps(INVALID_SCHEMA), encoding="utf-8")

    db_path = base_dir / "synthetic.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE players ("
            "user_id INTEGER, version TEXT, retention_1 INTEGER, "
            "retention_7 INTEGER, score REAL)"
        )
        rows = [
            (1, "control", 1, 1, 10.0),
            (2, "control", 1, 0, 20.0),
            (3, "control", 1, 0, 30.0),
            (4, "control", 0, 0, 40.0),
            (5, "control", 0, 0, None),
            (6, "treatment", 1, 1, 15.0),
            (7, "treatment", 1, 1, 25.0),
            (8, "treatment", 1, 0, 35.0),
            (9, "treatment", 1, 0, 45.0),
            (10, "treatment", 0, 0, 55.0),
        ]
        conn.executemany("INSERT INTO players VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()

    return csv_path, db_path, schema_path, bad_schema_path


def _assert_ground_truth_profile(payload: dict[str, Any]) -> None:
    assert payload["info"]["rows"] == 10
    assert payload["info"]["columns"] == 5
    assert payload["duplicate_rows"] == 0
    cols = {col["name"]: col for col in payload["columns"]}
    assert cols["score"]["missing_count"] == 1


def _assert_ground_truth_ab(payload: dict[str, Any]) -> None:
    assert payload["srm"]["status"] == "ok"
    groups = {g["group"]: g["count"] for g in payload["srm"]["groups"]}
    assert groups == {"control": 5, "treatment": 5}
    props = {r["metric"]: r for r in payload["proportion_tests"]}
    assert props["retention_1"]["control_rate"] == pytest.approx(0.6)
    assert props["retention_1"]["treatment_rate"] == pytest.approx(0.8)
    assert props["retention_7"]["control_rate"] == pytest.approx(0.2)
    assert props["retention_7"]["treatment_rate"] == pytest.approx(0.4)


def _assert_ground_truth_retention(payload: dict[str, Any]) -> None:
    assert payload["total_users"] == 10
    overall = {w["label"]: w for w in payload["overall_windows"]}
    assert overall["D1"]["retained_count"] == 7
    assert overall["D1"]["rate"] == pytest.approx(0.7)
    assert overall["D7"]["retained_count"] == 3
    assert overall["D7"]["rate"] == pytest.approx(0.3)


def _run_cli_json(
    capsys: pytest.CaptureFixture[str],
    args: list[str],
) -> tuple[int, Any]:
    code = cli_main(args)
    captured = capsys.readouterr()
    return code, json.loads(captured.out)


def _parse_mcp_payload(result: Any) -> dict[str, Any]:
    text = result.content[0].text
    return json.loads(text)


def test_cross_interface_e2e_and_determinism(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    csv_path, db_path, schema_path, bad_schema_path = _create_synthetic_assets(tmp_path)

    # 1. CLI + SQLite + determinism
    code, cli_profile_1 = _run_cli_json(
        capsys, ["profile", str(csv_path), "--format", "json"]
    )
    assert code == 0
    code, cli_profile_2 = _run_cli_json(
        capsys, ["profile", str(csv_path), "--format", "json"]
    )
    assert code == 0
    assert cli_profile_1 == cli_profile_2
    _assert_ground_truth_profile(cli_profile_1)

    code, cli_valid = _run_cli_json(
        capsys,
        ["validate", str(csv_path), "--schema", str(schema_path), "--format", "json"],
    )
    assert code == 0
    assert cli_valid["is_valid"] is True

    code, cli_invalid = _run_cli_json(
        capsys,
        [
            "validate",
            str(csv_path),
            "--schema",
            str(bad_schema_path),
            "--format",
            "json",
        ],
    )
    assert code == 1
    assert cli_invalid["is_valid"] is False

    code, cli_sql = _run_cli_json(
        capsys,
        [
            "sql",
            "--db",
            str(db_path),
            "--query",
            "SELECT user_id, version FROM players ORDER BY user_id",
            "--format",
            "json",
        ],
    )
    assert code == 0
    assert cli_sql["row_count"] == 10

    code, cli_ab = _run_cli_json(
        capsys,
        [
            "ab",
            "--db",
            str(db_path),
            "--sql",
            "SELECT version, retention_1, retention_7 FROM players",
            "--group-col",
            "version",
            "--control",
            "control",
            "--treatment",
            "treatment",
            "--prop-metrics",
            "retention_1,retention_7",
            "--format",
            "json",
        ],
    )
    assert code == 0
    _assert_ground_truth_ab(cli_ab)

    code, cli_ret = _run_cli_json(
        capsys,
        [
            "retention",
            str(csv_path),
            "--flag-cols",
            "D1=retention_1,D7=retention_7",
            "--cohort-col",
            "version",
            "--format",
            "json",
        ],
    )
    assert code == 0
    _assert_ground_truth_retention(cli_ret)

    # Verify Markdown contracts and validate exit codes through the CLI.
    markdown_cases = [
        (["profile", str(csv_path)], 0, "# Data Profile:"),
        (
            ["validate", str(csv_path), "--schema", str(schema_path)],
            0,
            "# Schema Validation Report:",
        ),
        (
            ["validate", str(csv_path), "--schema", str(bad_schema_path)],
            1,
            "# Schema Validation Report:",
        ),
        (
            ["sql", "--db", str(db_path), "--query", "SELECT COUNT(*) FROM players"],
            0,
            "# SQL Query Result",
        ),
        (
            [
                "ab", str(csv_path), "--group-col", "version",
                "--control", "control", "--treatment", "treatment",
                "--prop-metrics", "retention_1,retention_7",
            ],
            0,
            "# A/B Experiment Report:",
        ),
        (
            [
                "retention", str(csv_path),
                "--flag-cols", "D1=retention_1,D7=retention_7",
            ],
            0,
            "# Retention Report:",
        ),
    ]
    for args, expected_code, heading in markdown_cases:
        assert cli_main([*args, "--format", "md"]) == expected_code
        assert heading in capsys.readouterr().out

    # 2. FastAPI + Plotly (strict JSON + offline HTML)
    client = TestClient(create_app())
    assert client.get("/health").json()["status"] == "ok"

    raw_csv = csv_path.read_bytes()
    api_profile = client.post(
        "/api/v1/profile",
        files={"file": ("synthetic.csv", raw_csv, "text/csv")},
        data={"include_charts": "true"},
    )
    assert api_profile.status_code == 200
    api_profile_json = api_profile.json()
    json.dumps(api_profile_json, allow_nan=False)
    _assert_ground_truth_profile(api_profile_json)
    assert "missingness" in api_profile_json["charts"]

    for schema, expected_valid in [(VALID_SCHEMA, True), (INVALID_SCHEMA, False)]:
        api_validation = client.post(
            "/api/v1/validate",
            files={"file": ("synthetic.csv", raw_csv, "text/csv")},
            data={"schema_json": json.dumps(schema)},
        )
        assert api_validation.status_code == 200
        validation_payload = api_validation.json()
        json.dumps(validation_payload, allow_nan=False)
        assert validation_payload["is_valid"] is expected_valid

    offline_html = render_figure_html(build_missingness_chart(api_profile_json))
    assert 'src="https://cdn.plot.ly' not in offline_html.lower()
    assert len(offline_html) > 1_000_000

    api_ab = client.post(
        "/api/v1/ab",
        files={"file": ("synthetic.csv", raw_csv, "text/csv")},
        data={
            "group_col": "version",
            "control": "control",
            "treatment": "treatment",
            "prop_metrics": "retention_1,retention_7",
            "include_charts": "true",
        },
    )
    assert api_ab.status_code == 200
    api_ab_json = api_ab.json()
    json.dumps(api_ab_json, allow_nan=False)
    _assert_ground_truth_ab(api_ab_json)

    api_ret = client.post(
        "/api/v1/retention",
        files={"file": ("synthetic.csv", raw_csv, "text/csv")},
        data={
            "flag_cols": "D1=retention_1,D7=retention_7",
            "cohort_col": "version",
            "include_charts": "true",
        },
    )
    assert api_ret.status_code == 200
    api_ret_json = api_ret.json()
    json.dumps(api_ret_json, allow_nan=False)
    _assert_ground_truth_retention(api_ret_json)

    # 3. LangGraph orchestrator (valid A/B + retention + schema-violation gate)
    ab_state = run_analytics_workflow(
        csv_path,
        task="ab",
        schema=VALID_SCHEMA,
        ab_params={
            "group_column": "version",
            "control_group": "control",
            "treatment_group": "treatment",
            "proportion_metrics": ("retention_1", "retention_7"),
        },
        summarize=True,
        llm_provider_factory=DisabledProvider,
    )
    assert ab_state["errors"] == []
    _assert_ground_truth_profile(ab_state["profile_report"])
    _assert_ground_truth_ab(ab_state["ab_report"])
    assert ab_state["validation_report"]["is_valid"] is True
    assert ab_state["summary"] is not None
    assert ab_state["summary"]["used_fallback"] is True

    ret_state = run_analytics_workflow(
        csv_path,
        task="retention",
        schema=VALID_SCHEMA,
        retention_params={
            "flag_columns": {"D1": "retention_1", "D7": "retention_7"},
            "cohort_column": "version",
        },
    )
    assert ret_state["errors"] == []
    _assert_ground_truth_retention(ret_state["retention_report"])
    assert ret_state["validation_report"]["is_valid"] is True

    blocked_state = run_analytics_workflow(
        csv_path,
        task="ab",
        schema=INVALID_SCHEMA,
        ab_params={
            "group_column": "version",
            "control_group": "control",
            "treatment_group": "treatment",
            "proportion_metrics": ("retention_1",),
        },
    )
    assert blocked_state["validation_report"]["is_valid"] is False
    assert "ab" not in blocked_state["executed_steps"]

    # 4. Cross-interface parity assertions
    assert (
        cli_profile_1["info"]["rows"]
        == api_profile_json["info"]["rows"]
        == ab_state["profile_report"]["info"]["rows"]
        == 10
    )
    assert (
        cli_ab["proportion_tests"][0]["control_rate"]
        == api_ab_json["proportion_tests"][0]["control_rate"]
        == ab_state["ab_report"]["proportion_tests"][0]["control_rate"]
        == pytest.approx(0.6)
    )
    assert (
        cli_ret["overall_windows"][0]["rate"]
        == api_ret_json["overall_windows"][0]["rate"]
        == ret_state["retention_report"]["overall_windows"][0]["rate"]
        == pytest.approx(0.7)
    )


def test_mcp_stdio_transport_e2e(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()

    csv_path, db_path, _, _ = _create_synthetic_assets(allowed)
    secret_csv = outside / "secret.csv"
    secret_csv.write_text(CSV_CONTENT, encoding="utf-8")

    server_script = (
        "from aae.mcp import create_mcp_server; "
        f"create_mcp_server(allowed_roots=[{str(allowed)!r}]).run()"
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", server_script],
    )

    async def _run() -> None:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                tools_resp = await session.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                assert tool_names == {
                    "profile_dataset",
                    "validate_dataset",
                    "evaluate_ab",
                    "compute_retention",
                    "query_sqlite_readonly",
                }

                profile_res = await session.call_tool(
                    "profile_dataset", {"path": str(csv_path)}
                )
                assert not profile_res.is_error
                _assert_ground_truth_profile(_parse_mcp_payload(profile_res))

                validate_res = await session.call_tool(
                    "validate_dataset",
                    {"path": str(csv_path), "schema_dict": VALID_SCHEMA},
                )
                assert not validate_res.is_error
                assert _parse_mcp_payload(validate_res)["is_valid"] is True

                ab_res = await session.call_tool(
                    "evaluate_ab",
                    {
                        "path": str(csv_path),
                        "group_column": "version",
                        "control_group": "control",
                        "treatment_group": "treatment",
                        "proportion_metrics": ["retention_1", "retention_7"],
                    },
                )
                assert not ab_res.is_error
                _assert_ground_truth_ab(_parse_mcp_payload(ab_res))

                ret_res = await session.call_tool(
                    "compute_retention",
                    {
                        "path": str(csv_path),
                        "flag_columns": {"D1": "retention_1", "D7": "retention_7"},
                        "cohort_column": "version",
                    },
                )
                assert not ret_res.is_error
                _assert_ground_truth_retention(_parse_mcp_payload(ret_res))

                sql_res = await session.call_tool(
                    "query_sqlite_readonly",
                    {
                        "db_path": str(db_path),
                        "sql": "SELECT COUNT(*) AS cnt FROM players",
                    },
                )
                assert not sql_res.is_error
                assert _parse_mcp_payload(sql_res)["rows"] == [[10]]

                # Security: path traversal outside allowed_roots must fail.
                escape_res = await session.call_tool(
                    "profile_dataset", {"path": str(secret_csv)}
                )
                assert escape_res.is_error

                # Security: SQL mutation must fail and leave DB intact.
                mut_res = await session.call_tool(
                    "query_sqlite_readonly",
                    {"db_path": str(db_path), "sql": "DROP TABLE players"},
                )
                assert mut_res.is_error

    asyncio.run(_run())

    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    finally:
        conn.close()
    assert count == 10


def test_sql_editor_allowlist_and_ai_insights_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify SQL Editor allowlist, deny-by-default isolation, and AI Insights."""
    csv_path, db_path, _, _ = _create_synthetic_assets(tmp_path)
    monkeypatch.delenv("AAE_OLLAMA_URL", raising=False)
    monkeypatch.delenv("AAE_OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("AAE_ALLOWED_DBS", raising=False)

    # 1. Deny-by-default when no allowlist is configured.
    default_client = TestClient(create_app())
    health = default_client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": "0.2.0b0"}
    assert default_client.get("/api/v1/sql/databases").json() == {"databases": []}
    assert (
        default_client.post(
            "/api/v1/sql",
            json={"db_alias": "demo", "query": "SELECT 1"},
        ).status_code
        == 403
    )

    # 2. AI Insights deterministic fallback without Ollama configured.
    csv_bytes = csv_path.read_bytes()
    fallback_resp = default_client.post(
        "/api/v1/profile",
        data={"summarize": "true"},
        files={"file": ("synthetic.csv", csv_bytes, "text/csv")},
    )
    assert fallback_resp.status_code == 200
    fallback_payload = fallback_resp.json()
    assert fallback_payload["info"]["rows"] == 10
    assert fallback_payload["summary"]["used_fallback"] is True
    assert fallback_payload["summary"]["usage"]["provider"] == "disabled"
    assert fallback_payload["summary"]["text"].strip()

    # 3. Allowlisted read-only SQL + mocked AI Insights provider.
    class _FakeOllamaProvider:
        name = "ollama"
        model = "qwen2.5"
        is_external = False

        def generate(self, request: Any) -> Any:
            from aae.llm.models import LLMResponse

            return LLMResponse(
                text="Mocked AI summary for synthetic dataset.",
                input_tokens=12,
                output_tokens=7,
                estimated_cost_usd=0.0,
            )

    allowlisted_client = TestClient(
        create_app(
            allowed_dbs={"demo": db_path},
            llm_provider_factory=_FakeOllamaProvider,
        )
    )

    dbs_resp = allowlisted_client.get("/api/v1/sql/databases")
    assert dbs_resp.status_code == 200
    assert dbs_resp.json() == {"databases": [{"alias": "demo"}]}
    assert str(db_path) not in dbs_resp.text

    query_resp = allowlisted_client.post(
        "/api/v1/sql",
        json={
            "db_alias": "demo",
            "query": "SELECT COUNT(*) AS cnt FROM players",
            "max_rows": 50,
        },
    )
    assert query_resp.status_code == 200
    assert query_resp.json()["columns"] == ["cnt"]
    assert query_resp.json()["rows"] == [[10]]
    assert query_resp.json()["truncated"] is False

    unknown_resp = allowlisted_client.post(
        "/api/v1/sql",
        json={"db_alias": "other", "query": "SELECT 1"},
    )
    assert unknown_resp.status_code == 403

    write_resp = allowlisted_client.post(
        "/api/v1/sql",
        json={"db_alias": "demo", "query": "DROP TABLE players"},
    )
    assert write_resp.status_code == 400

    ai_resp = allowlisted_client.post(
        "/api/v1/profile",
        data={"summarize": "true"},
        files={"file": ("synthetic.csv", csv_bytes, "text/csv")},
    )
    assert ai_resp.status_code == 200
    ai_payload = ai_resp.json()
    assert ai_payload["summary"]["used_fallback"] is False
    assert ai_payload["summary"]["usage"]["provider"] == "ollama"
    assert ai_payload["summary"]["text"] == "Mocked AI summary for synthetic dataset."

    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    finally:
        conn.close()
    assert count == 10
