# End-to-End Analyst Demo

This walkthrough demonstrates a complete product-analytics workflow using AAE `v1.0.0`.

## 1. Start the Platform

```powershell
docker compose up --build -d
Start-Process "http://127.0.0.1:8000/"
Start-Process "http://127.0.0.1:8000/docs"
```

## 2. Dataset Profile & Schema Validation

1. Upload any CSV or XLSX file (for example, an A/B test export with columns `user_id`, `group`, `converted`, `revenue`, `d1`, `d7`).
2. In **Dataset Profile**, inspect row/column counts, missing ratios, duplicates, and quality issues.
3. In **Schema Validation**, define required columns, nullability, types, and bounds, then run validation as a data-quality gate.

## 3. Autonomous Analysis

1. Switch to **Autonomous Analysis**.
2. Enter a business question in English or Russian (for example: *"Did conversion improve in the A/B test and are there revenue anomalies?"*).
3. Optionally enable **AI Insights** (uses server-configured Ollama, or falls back deterministically when disabled).
4. Review the generated **Analysis Plan**, **Numeric Anomalies** (IQR + Z-score), **Data Quality Findings**, and **Top Numeric Correlations**.

## 4. A/B Experiment & Retention

- Open **A/B Experiment** to verify Sample Ratio Mismatch (SRM), two-proportion z-test, Mann-Whitney U, Holm/Bonferroni adjustment, and interactive Plotly diagnostics.
- Open **Retention** to inspect D1/D7 windows and cohort breakdowns (preserving empty cohorts and unavailable rates as `—`).

## 5. Workspace, Comparison & Export

1. Open **Workspace** to see all saved runs from the current browser session.
2. Select two runs in **Compare Two Saved Reports** to inspect metric deltas side by side.
3. Export any report as **JSON**, **Markdown**, **Copy Markdown**, or **PDF** (clean HTML-escaped print view).

## Analytics Workspace: two datasets

1. Open **Analytics Workspace**, add `players.csv` and `events.csv`, then ask `Join players and events on user_id`.
2. Inspect the executed `sql_query` tool, validation status and evidence. Switch chats to return to the associated dataset (re-upload local files after reload if needed).
3. For a local checkout with the warehouse extra, Parquet is supported; the packaged Docker image includes it. The browser regression uses an explicitly mocked SSE fixture, while API tests verify the real deterministic JOIN separately.
4. Local Ollama evaluation: run `python scripts/evaluate_agent.py --ollama-url http://127.0.0.1:11434 --model qwen2.5:7b --out EVALUATION_OLLAMA.md --json-out evaluation_ollama.json` with the model available. Do not overwrite the deterministic baseline or report model accuracy before the run completes.
