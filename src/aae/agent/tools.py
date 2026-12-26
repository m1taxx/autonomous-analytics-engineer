"""Typed, allowlisted tool registry with strict Pydantic validation."""

from collections.abc import Sequence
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


class FilterParams(_StrictToolParams):
    column: str = Field(min_length=1)
    op: str = Field(pattern=r"^(eq|ne|gt|gte|lt|lte|contains)$")
    value: Any
    limit: int = Field(default=50, ge=1, le=500)


class GroupAggParams(_StrictToolParams):
    group_by: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    agg: str = Field(default="mean", pattern=r"^(count|sum|mean|median|min|max)$")
    limit: int = Field(default=25, ge=1, le=200)


class DistributionParams(_StrictToolParams):
    column: str = Field(min_length=1)
    bins: int = Field(default=8, ge=2, le=30)


class CorrelationMatrixParams(_StrictToolParams):
    columns: list[str] | None = None


class SegmentCompareParams(_StrictToolParams):
    segment_column: str = Field(min_length=1)
    metric_column: str = Field(min_length=1)


class LinearRegressionParams(_StrictToolParams):
    x_column: str = Field(min_length=1)
    y_column: str = Field(min_length=1)


class TimeSeriesParams(_StrictToolParams):
    time_column: str = Field(min_length=1)
    metric_column: str = Field(min_length=1)
    limit: int = Field(default=100, ge=1, le=500)


class SQLQueryParams(_StrictToolParams):
    sql: str = Field(min_length=1)
    max_rows: int = Field(default=200, ge=1, le=1000)


class TextToSQLParams(_StrictToolParams):
    question: str = Field(min_length=1)
    max_rows: int = Field(default=200, ge=1, le=1000)
    max_retries: int = Field(default=2, ge=0, le=3)


TOOL_MODELS: dict[str, type[_StrictToolParams]] = {
    "profile": ProfileParams,
    "ab": ABParams,
    "retention": RetentionParams,
    "anomalies": AnomaliesParams,
    "correlations": CorrelationsParams,
    "chart": ChartsParams,
    "charts": ChartsParams,
    "filter": FilterParams,
    "group_agg": GroupAggParams,
    "distribution": DistributionParams,
    "correlation_matrix": CorrelationMatrixParams,
    "segment_compare": SegmentCompareParams,
    "linear_regression": LinearRegressionParams,
    "time_series": TimeSeriesParams,
    "sql_query": SQLQueryParams,
    "text_to_sql": TextToSQLParams,
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    "profile": "Dataset dimensions, duplicates, missingness, and quality issues.",
    "ab": "A/B experiment evaluation: SRM check, proportion z-test, Mann-Whitney U.",
    "retention": "Overall and cohort retention rates from binary retention flags.",
    "anomalies": "Tukey IQR and Z-score outlier detection for numeric columns.",
    "correlations": "Pairwise Pearson correlation scan across numeric columns.",
    "chart": "Build inline Plotly visualizations for computed analyses.",
    "charts": "Build inline Plotly visualizations for computed analyses.",
    "filter": "Filter rows using an explicit comparison operator.",
    "group_agg": "Group rows by a category and aggregate a numeric metric.",
    "distribution": "Histogram bins and summary statistics for a numeric column.",
    "correlation_matrix": "Full pairwise Pearson correlation matrix.",
    "segment_compare": "Compare mean, median, std, and lift across segments.",
    "linear_regression": "Simple OLS linear regression (slope, intercept, R2, RMSE).",
    "time_series": "Time-ordered metric aggregation, moving average, and trend.",
    "sql_query": "Controlled read-only SQL across registered tables (JOIN/window).",
    "text_to_sql": (
        "Generate, validate, execute, and self-correct read-only SQL from a "
        "natural-language question across registered tables."
    ),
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


# These tools address the primary attached table, not arbitrary SQL expressions.
COLUMN_PARAMETERS: dict[str, tuple[str, ...]] = {
    "filter": ("column",),
    "group_agg": ("group_by", "metric"),
    "distribution": ("column",),
    "correlation_matrix": ("columns",),
    "segment_compare": ("segment_column", "metric_column"),
    "linear_regression": ("x_column", "y_column"),
    "time_series": ("time_column", "metric_column"),
}


def validate_column_references(
    call: PlannedToolCall, columns: Sequence[str],
) -> str | None:
    """Reject nonexistent primary-table columns before tool execution."""
    available = set(columns)
    for key in COLUMN_PARAMETERS.get(call.tool, ()):
        raw = call.params.get(key)
        values = raw if isinstance(raw, list) else [raw]
        for value in values:
            if value is None:
                continue
            if value not in available:
                names = ", ".join(str(col) for col in columns[:60])
                return (
                    f"Invalid column reference for {call.tool}.{key}: {value!r}. "
                    f"Use an exact primary-table column name from: {names}. "
                    "Aggregation functions belong in their separate parameters, "
                    "not in column names. Select a corrected computation."
                )
    return None
