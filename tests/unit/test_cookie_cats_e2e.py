"""End-to-end tests for Cookie Cats CSV -> SQLite -> read-only SQL -> CLI reports."""

import importlib.util
import json
from pathlib import Path

import pytest

EXAMPLE_PATH = (
    Path(__file__).resolve().parents[2] / "examples" / "cookie_cats_sqlite_e2e.py"
)
COOKIE_CATS_PATH = Path(r"C:\my_projects\cookie-cats-ab-test\data\players.csv")


def _load_demo_module():
    spec = importlib.util.spec_from_file_location(
        "cookie_cats_sqlite_e2e", EXAMPLE_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cookie_cats_e2e_synthetic_sqlite(tmp_path: Path) -> None:
    demo = _load_demo_module()
    csv_path = tmp_path / "players.csv"
    csv_path.write_text(
        "userid,version,sum_gamerounds,retention_1,retention_7\n"
        "1,gate_30,10,1,1\n"
        "2,gate_30,20,0,0\n"
        "3,gate_30,,1,0\n"
        "4,gate_40,15,1,0\n"
        "5,gate_40,49854,1,1\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    artifacts = demo.run_cookie_cats_e2e(csv_path, out_dir)

    ab_payload = json.loads(artifacts["ab_json"].read_text(encoding="utf-8"))
    assert ab_payload["source_name"] == "sql:sqlite"
    assert ab_payload["continuous_tests"][0]["outlier_max"] == 49854.0
    assert "outliers_detected" in ab_payload["flags"]

    sql_md = artifacts["sql_md"].read_text(encoding="utf-8")
    assert "49854" in sql_md
    assert "—" in sql_md  # missing sum_gamerounds preserved as None -> '—'

    ret_payload = json.loads(artifacts["ret_json"].read_text(encoding="utf-8"))
    assert ret_payload["source_name"] == "sql:sqlite"
    assert ret_payload["total_users"] == 5


@pytest.mark.skipif(
    not COOKIE_CATS_PATH.exists(),
    reason="Cookie Cats dataset not present locally",
)
def test_cookie_cats_e2e_real_dataset(tmp_path: Path) -> None:
    demo = _load_demo_module()
    artifacts = demo.run_cookie_cats_e2e(COOKIE_CATS_PATH, tmp_path / "out")

    ab_payload = json.loads(artifacts["ab_json"].read_text(encoding="utf-8"))
    assert ab_payload["srm"]["status"] == "borderline"
    assert "srm_borderline" in ab_payload["flags"]
    assert "outliers_detected" in ab_payload["flags"]
    assert "borderline_result" in ab_payload["flags"]
    assert ab_payload["continuous_tests"][0]["outlier_max"] == 49854.0

    ab_md = artifacts["ab_md"].read_text(encoding="utf-8")
    assert "`srm_borderline`" in ab_md
    assert "`outliers_detected`" in ab_md

    ret_payload = json.loads(artifacts["ret_json"].read_text(encoding="utf-8"))
    assert ret_payload["total_users"] == 90189
