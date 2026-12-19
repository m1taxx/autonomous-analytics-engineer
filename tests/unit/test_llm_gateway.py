"""Unit tests for the privacy-gated LLM Gateway."""

from pathlib import Path

from aae.data import profile_csv
from aae.llm import (
    DisabledProvider,
    LLMGateway,
    LLMRequest,
    LLMResponse,
    sanitize_report_payload,
)
from aae.reporting import profile_to_dict


class _RecordingProvider:
    def __init__(
        self,
        *,
        name: str = "fake-cloud",
        model: str = "test-model-v1",
        is_external: bool = True,
        response_text: str = "Summary from provider.",
        error: Exception | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self.is_external = is_external
        self.response_text = response_text
        self.error = error
        self.requests: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return LLMResponse(
            text=self.response_text,
            input_tokens=120,
            output_tokens=45,
            estimated_cost_usd=0.0012,
        )


def _sample_report_with_secrets() -> dict[str, object]:
    return {
        "info": {
            "rows": 100,
            "columns": 2,
            "source_name": "customers.csv",
            "local_path": "C:/private/customers.csv",
        },
        "columns": [
            {
                "name": "email",
                "dtype": "str",
                "missing_count": 0,
                "missing_ratio": 0.0,
                "unique_count": 100,
                "numeric_stats": None,
                "sample_values": ["alice@example.com", "bob@example.com"],
            },
            {
                "name": "spend",
                "dtype": "float64",
                "missing_count": 2,
                "missing_ratio": 0.02,
                "unique_count": 90,
                "numeric_stats": {
                    "min": 5.0,
                    "max": 900.0,
                    "mean": 45.0,
                    "median": 30.0,
                    "std": 80.0,
                    "raw_tail": [850.0, 900.0],
                },
            },
        ],
        "duplicate_rows": 1,
        "issues": [
            {
                "code": "outliers_detected",
                "severity": "warning",
                "message": "Found 2 outliers.",
                "column": "spend",
                "internal_note": "drop this key",
            }
        ],
        "sample_rows": [{"email": "alice@example.com", "spend": 900.0}],
        "raw_emails": ["alice@example.com"],
    }


def test_sanitizer_allowlists_only_aggregate_fields() -> None:
    raw = _sample_report_with_secrets()
    sanitized = sanitize_report_payload(raw)

    assert "sample_rows" not in sanitized
    assert "raw_emails" not in sanitized
    assert "local_path" not in sanitized["info"]
    assert "sample_values" not in sanitized["columns"][0]
    assert "raw_tail" not in sanitized["columns"][1]["numeric_stats"]
    assert "internal_note" not in sanitized["issues"][0]

    # Original dictionary must remain unchanged.
    assert "sample_rows" in raw


def test_external_provider_blocked_by_default() -> None:
    provider = _RecordingProvider(is_external=True)
    gateway = LLMGateway(provider)

    result = gateway.generate_summary(_sample_report_with_secrets())

    assert provider.requests == []
    assert result.used_fallback is True
    assert result.fallback_reason is not None
    assert "allow_external" in result.fallback_reason
    assert "customers.csv" in result.summary
    assert "outliers_detected" in result.summary
    assert result.usage.provider == "fake-cloud"
    assert result.usage.latency_ms >= 0.0
    assert result.usage.input_tokens == 0


def test_external_provider_allowed_receives_only_sanitized_payload() -> None:
    provider = _RecordingProvider(is_external=True)
    gateway = LLMGateway(provider)

    result = gateway.generate_summary(
        _sample_report_with_secrets(),
        allow_external=True,
        timeout_s=15.0,
    )

    assert len(provider.requests) == 1
    sent_payload = provider.requests[0].payload
    assert "sample_rows" not in sent_payload
    assert "raw_emails" not in sent_payload
    assert provider.requests[0].timeout_s == 15.0

    assert result.used_fallback is False
    assert result.fallback_reason is None
    assert result.summary == "Summary from provider."
    assert result.usage.provider == "fake-cloud"
    assert result.usage.model == "test-model-v1"
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 45
    assert result.usage.estimated_cost_usd == 0.0012
    assert result.usage.latency_ms >= 0.0


def test_local_provider_runs_without_allow_external() -> None:
    provider = _RecordingProvider(
        name="local-ollama",
        model="qwen2.5",
        is_external=False,
        response_text="Local summary.",
    )
    gateway = LLMGateway(provider)

    result = gateway.generate_summary(_sample_report_with_secrets())

    assert len(provider.requests) == 1
    assert result.used_fallback is False
    assert result.summary == "Local summary."


def test_provider_timeout_falls_back_deterministically() -> None:
    provider = _RecordingProvider(
        is_external=True,
        error=TimeoutError("request timed out"),
    )
    gateway = LLMGateway(provider)

    result = gateway.generate_summary(
        _sample_report_with_secrets(),
        allow_external=True,
    )

    assert result.used_fallback is True
    assert result.fallback_reason is not None
    assert "TimeoutError" in result.fallback_reason
    assert "100 rows" in result.summary


def test_integration_with_profile_to_dict(tmp_path: Path) -> None:
    csv_path = tmp_path / "mini.csv"
    csv_path.write_text("id,val\n1,10\n2,20\n", encoding="utf-8")

    report = profile_to_dict(profile_csv(csv_path))
    result = LLMGateway(DisabledProvider()).generate_summary(report)

    assert result.used_fallback is True
    assert "mini.csv" in result.summary
    assert "2 rows" in result.summary
    assert result.usage.provider == "disabled"
