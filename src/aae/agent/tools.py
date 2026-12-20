"""Typed, allowlisted tool registry with strict Pydantic validation."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aae.agent.models import PlannedToolCall


class _StrictToolParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProfileParams(_StrictToolParams):
    include_quality: bool = True


class ABParams(_StrictToolParams):
    alpha: float = Field(default=0.05, gt=0.0, lt=1.0)


class RetentionParams(_StrictToolParams):
    include_cohorts: bool = True


class AnomaliesParams(_StrictToolParams):
    method: str = Field(default="iqr_zscore", pattern=r"^(iqr|zscore|iqr_zscore)$")


class CorrelationsParams(_StrictToolParams):
    min_abs_r: float = Field(default=0.3, ge=0.0, le=1.0)


class ChartsParams(_StrictToolParams):
    max_charts: int = Field(default=3, ge=1, le=5)


TOOL_MODELS: dict[str, type[_StrictToolParams]] = {
    "profile": ProfileParams,
    "ab": ABParams,
    "retention": RetentionParams,
    "anomalies": AnomaliesParams,
    "correlations": CorrelationsParams,
    "chart": ChartsParams,
    "charts": ChartsParams,
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    "profile": "Dataset dimensions, duplicates, missingness, and quality issues.",
    "ab": "A/B experiment evaluation: SRM check, proportion z-test, Mann-Whitney U.",
    "retention": "Overall and cohort retention rates from binary retention flags.",
    "anomalies": "Tukey IQR and Z-score outlier detection for numeric columns.",
    "correlations": "Pairwise Pearson correlation scan across numeric columns.",
    "chart": "Build inline Plotly visualizations for computed analyses.",
    "charts": "Build inline Plotly visualizations for computed analyses.",
}

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    name: {
        "description": TOOL_DESCRIPTIONS[name],
        "parameters": model.model_json_schema(),
    }
    for name, model in TOOL_MODELS.items()
}


def validate_tool_call(
    tool_name: str, raw_params: dict[str, Any] | None = None
) -> tuple[PlannedToolCall | None, str | None]:
    """Validate an allowlisted tool name and typed parameters.

    Returns (PlannedToolCall, None) when valid, or (None, error_message).
    """
    normalized = tool_name.strip().lower()
    model_cls = TOOL_MODELS.get(normalized)
    if model_cls is None:
        allowed = ", ".join(sorted(TOOL_MODELS))
        return None, f"Tool '{tool_name}' is not allowed. Allowed: {allowed}."

    params = {} if raw_params is None else raw_params
    if not isinstance(params, dict):
        return None, f"Parameters for '{normalized}' must be an object."

    try:
        validated = model_cls.model_validate(params)
    except ValidationError as exc:
        first = exc.errors()[0]
        loc = ".".join(str(p) for p in first.get("loc", ())) or "params"
        return None, f"Invalid parameter '{loc}' for '{normalized}': {first['msg']}"

    return PlannedToolCall(tool=normalized, params=validated.model_dump()), None
