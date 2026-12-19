# Autonomous Analytics Engineer (AAE)

Open-source platform for automating analytics and data engineering workflows with controlled autonomy.

**Core principle:** the LLM plans workflows and interprets results; deterministic tools (Python, SQL, profiling/validation libraries) perform all calculations.

## Current Status

Stage 1 (project scaffold) is initialized. No data profiling, LLM, or database features are implemented yet.

### Implemented
- Minimal `src/`-layout package structure (`aae`, `aae.data`).
- Project configuration (`pyproject.toml`) with `pytest` and `ruff`.

### Planned Next (MVP)
- CSV loading and deterministic Data Profiling (schema, shape, missing values, duplicates, basic statistics, quality flags).
- Unit tests on sample datasets.
- OpenSpec initialization for spec-driven changes.

## Project Structure

```text
autonomous-analytics-engineer/
├── src/
│   └── aae/
│       ├── __init__.py
│       └── data/
│           └── __init__.py
├── tests/
│   └── unit/
├── docs/
├── .gitignore
├── pyproject.toml
└── README.md
```

## Setup (Local Development)

Requires Python 3.12+.

```bash
python -m venv .venv
```

Activate the environment:
- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install the package in editable mode with dev tools:

```bash
pip install -e ".[dev]"
```
