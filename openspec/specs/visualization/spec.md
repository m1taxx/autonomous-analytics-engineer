# visualization Specification

## Purpose

TBD - created by archiving change plotly-visualization. Update Purpose after archive.

## Requirements

### Requirement: Deterministic Aggregate Chart Builders
The visualization package SHALL provide `build_missingness_chart`, `build_ab_srm_chart`, `build_ab_proportion_chart`, and `build_retention_chart` consuming only aggregate report dictionaries without recalculating statistics or accessing raw dataset rows.

#### Scenario: Charts preserve missing values and serialize as strict JSON
- **WHEN** a chart builder receives a report containing `None`, `NaN`, `Inf`, or empty cohorts
- **THEN** the returned figure dict preserves missing values as `None` (never `0`) and serializes cleanly with `json.dumps(fig, allow_nan=False)`.

### Requirement: Offline-First Safe HTML Export
The visualization package SHALL provide `render_figure_html(figure_dict, *, include_plotlyjs=True)` producing a self-contained offline HTML document without CDN dependencies by default and without raw string interpolation of untrusted labels into HTML or JavaScript.

#### Scenario: Offline HTML contains no CDN references and escapes untrusted labels
- **WHEN** a figure dict containing `<script>alert(1)</script>` in a label is exported via `render_figure_html`
- **THEN** the output is a complete HTML document without `cdn.plot.ly` and without an unescaped `<script>alert(1)</script>` tag.

### Requirement: Backward-Compatible FastAPI Chart Integration
The REST API endpoints `/api/v1/profile`, `/api/v1/ab`, and `/api/v1/retention` SHALL accept an optional `include_charts` form field defaulting to `False`; when `True`, responses SHALL include a `"charts"` dict containing the corresponding Plotly figure dicts, or return HTTP `501` if `plotly` is not installed.

#### Scenario: include_charts defaults to false and returns charts when enabled
- **WHEN** a client calls `/api/v1/ab` without `include_charts`
- **THEN** `"charts"` is omitted from the response; when called with `include_charts=true`, `"charts"` contains `"srm"` and `"proportions"`.
