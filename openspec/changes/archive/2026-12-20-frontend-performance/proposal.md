# Frontend startup performance

## Why

The dashboard's initial 4.9 MB JavaScript bundle includes Plotly even when a chart is not visible. Reduce the startup cost without changing the approved Graphite UI or analytics contracts.

## Scope

- Defer Plotly until a figure is visible; defer A/B diagnostics until expanded.
- Keep chart loading/failure local to the chart, and safely release resources.
- Check production startup JS budget in CI, add regression tests and document measurements.
- No dependency changes, backend changes or version bump.
