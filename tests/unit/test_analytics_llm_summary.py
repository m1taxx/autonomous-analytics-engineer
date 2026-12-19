"""Unit tests for allowlist-sanitized LLM summaries of A/B and retention reports."""

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from aae.cli import main
from aae.llm import (
    LLMGateway,
    LLMRequest,
    LLMResponse,
    sanitize_ab_payload,
    sanitize_retention_payload,
)


class _RecordingProvider:
    def __init__(self, *, is_external: bool = False, fail: bool = False) -> None:
        self.name = "fake-ext" if is_external else "fake-local"
        self.model = "mock-model"
        self.is_external = is_external
        self.fail = fail
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.fail:
            raise TimeoutError("mock timeout")
        return LLMResponse(
            text="Mock AI analytics summary.",
            input_tokens=42,
            output_tokens=18,
            estimated_cost_usd=0.0,
        )


def _sample_ab_dict() -> dict[str, Any]:
    return {
        "source_name": "players.csv",
        "group_column": "version",
        "control_group": "gate_30",
        "treatment_group": "gate_40",
        "alpha": 0.05,
        "correction_method": "holm",
        "flags": ["srm_borderline", "outliers_detected"],
        "raw_rows": [{"user_id": 123, "email": "secret@example.com"}],
        "srm": {
            "status": "borderline",
            "is_borderline": True,
            "is_mismatch": False,
            "srm_alpha": 0.001,
            "borderline_alpha": 0.01,
            "chi_square": 6.9,
            "p_value": 0.0086,
            "expected_ratio": [0.5, 0.5],
            "groups": [
                {"group": "gate_30", "count": 44700, "share": 0.4956},
                {"group": "gate_40", "count": 45489, "share": 0.5044},
            ],
            "secret_key": "should-be-stripped",
        },
        "proportion_tests": [
            {
                "metric": "retention_7",
                "control_group": "gate_30",
                "treatment_group": "gate_40",
                "control_size": 44700,
                "treatment_size": 45489,
                "control_rate": 0.1902,
                "treatment_rate": 0.182,
                "absolute_diff": -0.0082,
                "relative_diff": -0.0431,
                "z_stat": -3.16,
                "p_value": 0.0016,
                "adjusted_p_value": 0.0047,
                "significant": True,
                "flags": [],
                "user_ids": [1, 2, 3],
            }
        ],
        "continuous_tests": [
            {
                "metric": "sum_gamerounds",
                "control_group": "gate_30",
                "treatment_group": "gate_40",
                "control_size": 44700,
                "treatment_size": 45489,
                "control_median": 17.0,
                "treatment_median": 16.0,
                "control_mean": 51.34,
                "treatment_mean": 51.3,
                "u_stat": 1000.0,
                "z_stat": 1.95,
                "p_value": 0.0509,
                "adjusted_p_value": 0.1018,
                "significant": False,
                "outlier_count": 10177,
                "outlier_max": 49854.0,
                "flags": ["outliers_detected", "borderline_result"],
            }
        ],
    }


def _sample_retention_dict() -> dict[str, Any]:
    return {
        "source_name": "events.csv",
        "total_users": 2,
        "raw_rows": [{"user_id": "u1"}],
        "overall_windows": [
            {"label": "D1", "cohort_size": 2, "retained_count": 1, "rate": 0.5}
        ],
        "cohorts": [
            {
                "cohort_key": "2026-01-01",
                "cohort_size": 2,
                "is_empty": False,
                "users": ["u1", "u2"],
                "windows": [
                    {
                        "label": "D1",
                        "cohort_size": 2,
                        "retained_count": 1,
                        "rate": 0.5,
                    }
                ],
            }
        ],
    }


def test_sanitize_ab_and_retention_strip_unexpected_keys() -> None:
    ab_clean = sanitize_ab_payload(_sample_ab_dict())
    assert "raw_rows" not in ab_clean
    assert "secret_key" not in ab_clean["srm"]
    assert "user_ids" not in ab_clean["proportion_tests"][0]
    assert ab_clean["flags"] == ["srm_borderline", "outliers_detected"]

    ret_clean = sanitize_retention_payload(_sample_retention_dict())
    assert "raw_rows" not in ret_clean
    assert "users" not in ret_clean["cohorts"][0]
    assert ret_clean["total_users"] == 2


def test_gateway_blocks_external_provider_for_ab_summary() -> None:
    provider = _RecordingProvider(is_external=True)
    result = LLMGateway(provider).generate_ab_summary(
        _sample_ab_dict(), allow_external=False
    )
    assert provider.requests == []
    assert result.used_fallback is True
    assert "srm_borderline" in result.summary
    assert "borderline" in result.summary


def test_gateway_retention_summary_sanitizes_and_succeeds() -> None:
    provider = _RecordingProvider(is_external=False)
    result = LLMGateway(provider).generate_retention_summary(_sample_retention_dict())
    assert result.used_fallback is False
    assert result.summary == "Mock AI analytics summary."
    assert len(provider.requests) == 1
    sent_payload = provider.requests[0].payload
    assert "raw_rows" not in sent_payload
    assert "users" not in sent_payload["cohorts"][0]


def test_cli_ab_and_retention_summarize_fallback_and_opt_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "exp.csv"
    csv_path.write_text(
        "version,retention_1,sum_gamerounds\n"
        "A,1,10\n"
        "A,0,20\n"
        "B,1,15\n"
        "B,1,30\n",
        encoding="utf-8",
    )

    with patch("aae.cli.OllamaProvider") as mock_provider_cls:
        code_no_sum = main(
            [
                "ab",
                str(csv_path),
                "--group-col",
                "version",
                "--control",
                "A",
                "--treatment",
                "B",
                "--prop-metrics",
                "retention_1",
                "--format",
                "json",
            ]
        )
        assert code_no_sum == 0
        mock_provider_cls.assert_not_called()
        payload_no_sum = json.loads(capsys.readouterr().out)
        assert "summary" not in payload_no_sum

    with patch("aae.cli.OllamaProvider", return_value=_RecordingProvider(fail=True)):
        code_ab_sum = main(
            [
                "ab",
                str(csv_path),
                "--group-col",
                "version",
                "--control",
                "A",
                "--treatment",
                "B",
                "--prop-metrics",
                "retention_1",
                "--cont-metrics",
                "sum_gamerounds",
                "--format",
                "json",
                "--summarize",
            ]
        )
        assert code_ab_sum == 0
        payload_ab = json.loads(capsys.readouterr().out)
        assert payload_ab["summary"]["used_fallback"] is True
        assert "SRM status" in payload_ab["summary"]["text"]

        code_ret_md = main(
            [
                "retention",
                str(csv_path),
                "--flag-cols",
                "D1=retention_1",
                "--format",
                "md",
                "--summarize",
            ]
        )
        assert code_ret_md == 0
        md_out = capsys.readouterr().out
        assert "## AI Summary" in md_out
        assert "Deterministic fallback used" in md_out
