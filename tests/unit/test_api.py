"""Unit tests for the FastAPI REST layer."""

import json

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aae.api import create_app  # noqa: E402


def _make_client(*, max_upload_bytes: int = 1024 * 1024) -> TestClient:
    return TestClient(create_app(max_upload_bytes=max_upload_bytes))


def test_health_endpoint() -> None:
    client = _make_client()
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_profile_csv_and_optional_summary_fallback() -> None:
    client = _make_client()
    csv_bytes = b"id,value\n1,10\n2,20\n3,30\n"

    response = client.post(
        "/api/v1/profile",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
        data={"summarize": "true"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["info"]["rows"] == 3
    assert body["info"]["columns"] == 2
    assert body["summary"]["used_fallback"] is True
    assert "3 rows" in body["summary"]["text"]


def test_validate_valid_invalid_and_malformed_schema() -> None:
    client = _make_client()
    schema = {
        "name": "players",
        "columns": [
            {"name": "id", "dtype": "int", "nullable": False, "unique": True},
            {"name": "score", "dtype": "float", "min_value": 0, "max_value": 100},
        ],
    }

    ok_resp = client.post(
        "/api/v1/validate",
        files={"file": ("ok.csv", b"id,score\n1,50.5\n2,99.0\n", "text/csv")},
        data={"schema_json": json.dumps(schema)},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["is_valid"] is True

    bad_resp = client.post(
        "/api/v1/validate",
        files={"file": ("bad.csv", b"id,score\n1,150.0\n1,20.0\n", "text/csv")},
        data={"schema_json": json.dumps(schema)},
    )
    assert bad_resp.status_code == 200
    bad_body = bad_resp.json()
    assert bad_body["is_valid"] is False
    assert len(bad_body["violations"]) >= 1

    malformed = client.post(
        "/api/v1/validate",
        files={"file": ("ok.csv", b"id,score\n1,50.5\n", "text/csv")},
        data={"schema_json": "{not-json"},
    )
    assert malformed.status_code == 400


def test_ab_and_retention_endpoints() -> None:
    client = _make_client()
    csv_bytes = (
        b"version,retention_1,retention_7,sum_gamerounds\n"
        b"gate_30,1,1,20\n"
        b"gate_30,0,0,5\n"
        b"gate_30,1,0,12\n"
        b"gate_30,0,0,3\n"
        b"gate_40,1,1,15\n"
        b"gate_40,1,0,8\n"
        b"gate_40,0,0,2\n"
        b"gate_40,0,0,1\n"
    )

    ab_resp = client.post(
        "/api/v1/ab",
        files={"file": ("players.csv", csv_bytes, "text/csv")},
        data={
            "group_col": "version",
            "control": "gate_30",
            "treatment": "gate_40",
            "prop_metrics": "retention_1,retention_7",
            "cont_metrics": "sum_gamerounds",
            "summarize": "true",
        },
    )
    assert ab_resp.status_code == 200
    ab_body = ab_resp.json()
    assert ab_body["srm"]["status"] == "ok"
    assert len(ab_body["proportion_tests"]) == 2
    assert len(ab_body["continuous_tests"]) == 1
    assert ab_body["summary"]["used_fallback"] is True

    ret_resp = client.post(
        "/api/v1/retention",
        files={"file": ("players.csv", csv_bytes, "text/csv")},
        data={
            "flag_cols": "D1=retention_1,D7=retention_7",
            "cohort_col": "version",
        },
    )
    assert ret_resp.status_code == 200
    ret_body = ret_resp.json()
    assert ret_body["total_users"] == 8
    assert len(ret_body["overall_windows"]) == 2
    assert len(ret_body["cohorts"]) == 2


def test_upload_extension_and_size_limits() -> None:
    client = _make_client(max_upload_bytes=16)

    bad_ext = client.post(
        "/api/v1/profile",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert "Unsupported file extension" in bad_ext.json()["detail"]

    too_big = client.post(
        "/api/v1/profile",
        files={"file": ("big.csv", b"a,b\n" + b"1,2\n" * 10, "text/csv")},
    )
    assert too_big.status_code == 413
    assert "maximum allowed size" in too_big.json()["detail"]
