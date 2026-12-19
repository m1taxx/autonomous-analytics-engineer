# Design: Plotly Visualization (`plotly-visualization`)

## Architecture
- `src/aae/viz/charts.py`: Pure functions consuming existing report dictionaries (`profile_to_dict`, `ab_report_to_dict`, `retention_to_dict`).
  - `_json_safe(value)`: recursively converts `NaN`/`Inf` to `None`, normalizes numeric scalars to plain Python `int`/`float`, tuples to lists, and preserves `None`.
  - `_build_figure_dict(fig)`: returns `_json_safe(fig.to_plotly_json())` (strict `json.dumps(..., allow_nan=False)` safe).
  - `render_figure_html(figure_dict, *, include_plotlyjs=True)`: builds a `plotly.graph_objects.Figure` from the sanitized dict and renders via `plotly.io.to_html(..., full_html=True, include_plotlyjs=include_plotlyjs)` so Plotly handles JSON/HTML escaping safely and works completely offline by default.
- `src/aae/api/app.py`: Lazy-imports `aae.viz` only when `include_charts=True`; raises HTTP `501` if `plotly` is missing. Default `include_charts=False` preserves full backward compatibility.

## Privacy & Safety
- Only aggregate fields from report dicts are plotted (no raw dataset rows).
- Missing metrics / empty cohorts stay `None` (rendered as gaps/omissions, never coerced to `0`).
- Zero recalculation of statistical metrics inside `aae.viz`.
