"""Optional Plotly visualization layer for AAE aggregate reports."""

from aae.viz.charts import (
    build_ab_proportion_chart,
    build_ab_srm_chart,
    build_missingness_chart,
    build_retention_chart,
    render_figure_html,
)

__all__ = [
    "build_ab_proportion_chart",
    "build_ab_srm_chart",
    "build_missingness_chart",
    "build_retention_chart",
    "render_figure_html",
]
