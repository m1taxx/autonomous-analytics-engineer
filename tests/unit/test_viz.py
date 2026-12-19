"""Unit tests for the optional Plotly visualization layer and API integration."""

import json

import pytest

pytest.importorskip("plotly")

from fastapi.testclient import TestClient  # noqa: E402

from aae.api import create_app  # noqa: E402
from aae.viz import (  # noqa: E402
    build_ab_proportion_chart,
    build_ab_srm_chart,
    build_missingness_chart,
    build_retention_chart,
    render_figure_html,
)


def _assert_strict_json(payload: dict) -> str:
    return json.dumps(payload, allow_nan=False)


def test_missingness_chart_preserves_none_and_sanitizes_non_finite() -> None:
    profile = {
        "columns": [
            {"name": "user_id", "missing_ratio": 0.0},
            {"name": "score", "missing_ratio": float("nan")},
            {"name": "note", "missing_ratio": None},
            {"name": "bad", "missing_ratio": float("inf")},
        ]
    }
    fig = build_missingness_chart(profile)
    _assert_strict_json(fig)
    trace = fig["data"][0]
    assert trace["x"] == ["user_id", "score", "note", "bad"]
    assert trace["y"] == [0.0, None, None, None]


def test_ab_srm_and_proportion_charts() -> None:
    ab_report = {
        "control_group": "gate_30",
        "treatment_group": "gate_40",
        "srm": {
            "status": "borderline",
            "expected_ratio": [0.5, 0.5],
            "groups": [
                {"group": "gate_30", "share": 0.495},
                {"group": "gate_40", "share": 0.505},
            ],
        },
        "proportion_tests": [
            {
                "metric": "retention_1",
                "control_rate": 0.448,
                "treatment_rate": 0.442,
                "significant": False,
            },
            {
                "metric": "retention_7",
                "control_rate": 0.190,
                "treatment_rate": 0.182,
                "significant": True,
            },
        ],
    }

    srm_fig = build_ab_srm_chart(ab_report)
    _assert_strict_json(srm_fig)
    assert srm_fig["data"][0]["name"] == "Observed"
    assert srm_fig["data"][1]["name"] == "Expected"
    assert srm_fig["data"][1]["y"] == [0.5, 0.5]

    prop_fig = build_ab_proportion_chart(ab_report)
    _assert_strict_json(prop_fig)
    assert prop_fig["data"][0]["name"] == "gate_30"
    assert prop_fig["data"][1]["name"] == "gate_40"
    assert prop_fig["data"][0]["x"] == ["retention_1", "retention_7 *"]


def test_retention_chart_preserves_empty_cohort_nones() -> None:
    retention_report = {
        "overall_windows": [
            {"label": "D1", "rate": 0.5},
            {"label": "D7", "rate": 0.2},
        ],
        "cohorts": [
            {
                "cohort_key": "2026-01-01",
                "windows": [
                    {"label": "D1", "rate": 0.6},
                    {"label": "D7", "rate": None},
                ],
            }
        ],
    }

    fig = build_retention_chart(retention_report)
    _assert_strict_json(fig)
    assert len(fig["data"]) == 2
    assert fig["data"][0]["name"] == "Overall"
    assert fig["data"][1]["name"] == "2026-01-01"
    assert fig["data"][1]["y"] == [0.6, None]


def test_render_figure_html_offline_and_escapes_script_tags() -> None:
    fig = build_missingness_chart(
        {"columns": [{"name": "<script>alert(1)</script>", "missing_ratio": 0.25}]}
    )
    html_doc = render_figure_html(fig)
    assert "<html" in html_doc.lower()
    assert len(html_doc) > 1_000_000
    assert 'src="https://cdn.plot.ly' not in html_doc.lower()
    assert "<script>alert(1)</script>" not in html_doc


def test_fastapi_include_charts_opt_in() -> None:
    client = TestClient(create_app())
    csv_bytes = (
        b"version,retention_1,retention_7,sum_gamerounds\n"
        b"gate_30,1,1,20\n"
        b"gate_30,0,0,5\n"
        b"gate_40,1,0,10\n"
        b"gate_40,0,0,2\n"
    )

    # Default include_charts=False keeps backward compatibility.
    default_resp = client.post(
        "/api/v1/profile",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
    )
    assert default_resp.status_code == 200
    assert "charts" not in default_resp.json()

    profile_resp = client.post(
        "/api/v1/profile",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
        data={"include_charts": "true"},
    )
    assert profile_resp.status_code == 200
    assert "missingness" in profile_resp.json()["charts"]

    ab_resp = client.post(
        "/api/v1/ab",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
        data={
            "group_col": "version",
            "control": "gate_30",
            "treatment": "gate_40",
            "prop_metrics": "retention_1,retention_7",
            "include_charts": "true",
        },
    )
    assert ab_resp.status_code == 200
    ab_charts = ab_resp.json()["charts"]
    assert "srm" in ab_charts
    assert "proportions" in ab_charts

    ret_resp = client.post(
        "/api/v1/retention",
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
        data={
            "flag_cols": "D1=retention_1,D7=retention_7",
            "cohort_col": "version",
            "include_charts": "true",
        },
    )
    assert ret_resp.status_code == 200
    assert "retention" in ret_resp.json()["charts"]
