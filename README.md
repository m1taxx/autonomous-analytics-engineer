# Autonomous Analytics Engineer (AAE)

Open-source platform for automating analytics and data engineering workflows with controlled autonomy.

**Core principle:** the LLM plans workflows and interprets results; deterministic tools (Python, Pandas, SQL, profiling/validation libraries) perform all calculations.

## Current Status

Stage 1 (project scaffold), OpenSpec setup, and the **CSV Data Profiling MVP** are implemented. No LLM, API, database, or agent orchestration features are implemented yet.

### Implemented
- Minimal `src/`-layout package structure (`aae`, `aae.data`).
- OpenSpec (`schema: spec-driven`) configured under `openspec/` with the `csv-data-profiling` change.
- Deterministic CSV profiler (`aae.data.profile_csv`) powered internally by Pandas and returning frozen `@dataclass` results (`DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`).
- Unit tests under `tests/unit/test_profiler.py` and runnable example under `examples/profile_sample_csv.py`.

### Planned Next
- Quality heuristics as next OpenSpec specs: outlier detection (e.g., IQR / tail checks) and ID-column detection (`unique_count == rows`).
- Excel, database (PostgreSQL, MySQL), and REST API connectors.
- LLM Gateway and AI interpretation of profiling results.
- FastAPI backend, SQL engine, Pandera validation, LangGraph workflows, visualization, and MCP.

## Project Structure

```text
autonomous-analytics-engineer/
├── src/
│   └── aae/
│       ├── __init__.py
│       └── data/
│           ├── __init__.py
│           ├── models.py
│           └── profiler.py
├── tests/
│   └── unit/
│       └── test_profiler.py
├── examples/
│   └── profile_sample_csv.py
├── openspec/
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

## Usage & Checks

Run the sample profiler example:

```bash
python examples/profile_sample_csv.py
```

Run tests and linter:

```bash
pytest
ruff check .
```
