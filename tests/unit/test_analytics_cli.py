"""Unit tests for analytics report renderers and aae ab / aae retention CLI commands."""

import json
from pathlib import Path

import pytest

from aae.analytics import (
    ABExperimentReport,
    CohortRetention,
    GroupCount,
    MannWhitneyResult,
    ProportionTestResult,
    RetentionReport,
    RetentionWindow,
    SRMResult,
)
from aae.cli import main
from aae.reporting import (
    render_ab_json,
    render_ab_markdown,
    render_retention_json,
    render_retention_markdown,
)

COOKIE_CATS_PATH = Path(r"C:\my_projects\cookie-cats-ab-test\data\players.csv")


def test_render_retention_preserves_none_and_empty_cohort() -> None:
    report = RetentionReport(
        source_name="cohorts.csv",
        total_users=2,
        overall_windows=(RetentionWindow("D1", 2, 1, 0.5),),
        cohorts=(
            CohortRetention(
                "2026-01-01", 2, (RetentionWindow("D1", 2, 1, 0.5),), False
            ),
            CohortRetention(
                "2026-01-02", 0, (RetentionWindow("D1", 0, 0, None),), True
            ),
        ),
    )

    payload = json.loads(render_retention_json(report))
    assert payload["cohorts"][1]["is_empty"] is True
    assert payload["cohorts"][1]["windows"][0]["rate"] is None

    md = render_retention_markdown(report)
    assert "## Overall Retention" in md
    assert "50.00%" in md
    assert "empty" in md
    assert "—" in md


def test_render_ab_preserves_none_and_flags() -> None:
    report = ABExperimentReport(
        source_name="exp.csv",
        group_column="variant",
        control_group="A",
        treatment_group="B",
        alpha=0.05,
        correction_method="holm",
        srm=SRMResult(
            groups=(GroupCount("A", 490, 0.49), GroupCount("B", 510, 0.51)),
            expected_ratio=(0.5, 0.5),
            chi_square=0.4,
            p_value=0.0086,
            srm_alpha=0.001,
            borderline_alpha=0.01,
            is_borderline=True,
            is_mismatch=False,
            status="borderline",
        ),
        proportion_tests=(
            ProportionTestResult(
                metric="conv",
                control_group="A",
                treatment_group="B",
                control_size=0,
                treatment_size=10,
                control_rate=None,
                treatment_rate=0.2,
                absolute_diff=None,
                relative_diff=None,
                z_stat=None,
                p_value=None,
                adjusted_p_value=None,
                significant=False,
                flags=("insufficient_data",),
            ),
        ),
        continuous_tests=(
            MannWhitneyResult(
                metric="rounds",
                control_group="A",
                treatment_group="B",
                control_size=50,
                treatment_size=50,
                control_median=17.0,
                treatment_median=16.0,
                control_mean=51.0,
                treatment_mean=50.0,
                u_stat=1200.0,
                z_stat=1.95,
                p_value=0.0509,
                adjusted_p_value=0.0509,
                significant=False,
                outlier_count=3,
                outlier_max=49854.0,
                flags=("outliers_detected", "borderline_result"),
            ),
        ),
        flags=("srm_borderline", "outliers_detected", "borderline_result"),
    )

    payload = json.loads(render_ab_json(report))
    assert payload["flags"] == [
        "srm_borderline",
        "outliers_detected",
        "borderline_result",
    ]
    assert payload["proportion_tests"][0]["p_value"] is None
    assert payload["proportion_tests"][0]["adjusted_p_value"] is None
    assert payload["continuous_tests"][0]["outlier_max"] == 49854.0

    md = render_ab_markdown(report)
    assert "`srm_borderline`" in md
    assert "`outliers_detected`" in md
    assert "`borderline_result`" in md
    assert "49854" in md or "4.985e+04" in md
    assert "—" in md


def test_cli_retention_flag_mode_and_out_file(tmp_path: Path) -> None:
    csv_path = tmp_path / "ret.csv"
    csv_path.write_text(
        "cohort,retention_1,retention_7\n"
        "A,1,1\n"
        "A,1,0\n"
        "B,0,0\n",
        encoding="utf-8",
    )
    out_path = tmp_path / "reports" / "ret.json"
    code = main(
        [
            "retention",
            str(csv_path),
            "--flag-cols",
            "D1=retention_1,D7=retention_7",
            "--cohort-col",
            "cohort",
            "--expected-cohorts",
            "A,B,C",
            "--format",
            "json",
            "--out",
            str(out_path),
        ]
    )
    assert code == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["total_users"] == 3
    by_cohort = {c["cohort_key"]: c for c in payload["cohorts"]}
    assert by_cohort["C"]["is_empty"] is True
    assert by_cohort["C"]["windows"][0]["rate"] is None


def test_cli_retention_event_mode_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "events.csv"
    csv_path.write_text(
        "user_id,cohort_date,event_date\n"
        "u1,2026-01-01,2026-01-02\n"
        "u1,2026-01-01,2026-01-08\n"
        "u2,2026-01-01,2026-01-01\n",
        encoding="utf-8",
    )
    code = main(
        [
            "retention",
            str(csv_path),
            "--user-col",
            "user_id",
            "--cohort-col",
            "cohort_date",
            "--event-col",
            "event_date",
            "--windows",
            "1,7",
            "--format",
            "md",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "# Retention Report: events.csv" in captured.out
    assert "50.00%" in captured.out


def test_cli_ab_error_handling(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope.csv"
    code = main(
        [
            "ab",
            str(missing),
            "--group-col",
            "version",
            "--control",
            "A",
            "--treatment",
            "B",
        ]
    )
    assert code == 1
    assert "Error:" in capsys.readouterr().err

    csv_path = tmp_path / "ret.csv"
    csv_path.write_text("cohort,retention_1\nA,1\n", encoding="utf-8")
    code_conflict = main(
        [
            "retention",
            str(csv_path),
            "--flag-cols",
            "retention_1",
            "--user-col",
            "u",
        ]
    )
    assert code_conflict == 1
    assert "Error:" in capsys.readouterr().err


@pytest.mark.skipif(
    not COOKIE_CATS_PATH.exists(),
    reason="Cookie Cats dataset not present locally",
)
def test_cli_ab_cookie_cats_json_and_md(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_json = tmp_path / "cookie_cats_ab.json"
    code_json = main(
        [
            "ab",
            str(COOKIE_CATS_PATH),
            "--group-col",
            "version",
            "--control",
            "gate_30",
            "--treatment",
            "gate_40",
            "--prop-metrics",
            "retention_1,retention_7",
            "--cont-metrics",
            "sum_gamerounds",
            "--correction",
            "holm",
            "--format",
            "json",
            "--out",
            str(out_json),
        ]
    )
    assert code_json == 0
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["srm"]["status"] == "borderline"
    assert "srm_borderline" in payload["flags"]
    assert "outliers_detected" in payload["flags"]
    assert "borderline_result" in payload["flags"]

    code_md = main(
        [
            "ab",
            str(COOKIE_CATS_PATH),
            "--group-col",
            "version",
            "--control",
            "gate_30",
            "--treatment",
            "gate_40",
            "--prop-metrics",
            "retention_1,retention_7",
            "--cont-metrics",
            "sum_gamerounds",
            "--format",
            "md",
        ]
    )
    assert code_md == 0
    md = capsys.readouterr().out
    assert "# A/B Experiment Report: players.csv" in md
    assert "`srm_borderline`" in md
    assert "`outliers_detected`" in md
