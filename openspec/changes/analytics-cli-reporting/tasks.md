## 1. Analytics Report Renderers
- [ ] 1.1 Create `src/aae/reporting/analytics_renderer.py` with `retention_to_dict`, `render_retention_json`, `render_retention_markdown`, `ab_report_to_dict`, `render_ab_json`, and `render_ab_markdown`
- [ ] 1.2 Re-export the new renderer functions from `src/aae/reporting/__init__.py`

## 2. CLI Subcommands
- [ ] 2.1 Add shared `_write_output` and parsing helpers for comma-separated flags in `src/aae/cli.py`
- [ ] 2.2 Add `aae ab` and `aae retention` subcommands to `build_parser()` and `main()` without changing `aae profile` behavior

## 3. Verification
- [ ] 3.1 Add `tests/unit/test_analytics_cli.py` covering JSON/Markdown serialization (including `None`, empty cohorts, `srm_borderline`, `outliers_detected`, `borderline_result`), CLI error handling, `aae ab`, `aae retention` (flag + event modes), and optional end-to-end Cookie Cats CLI run
- [ ] 3.2 Run `ruff check .` and `pytest` and verify all checks pass
