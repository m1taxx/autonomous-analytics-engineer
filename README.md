# Autonomous Analytics Engineer (AAE)

Open-source platform for automating analytics and data engineering workflows with controlled autonomy.

**Core principle:** the LLM plans workflows and interprets results; deterministic tools (Python, Pandas, SQL, profiling/validation libraries) perform all calculations.

## Current Status

Core OpenSpec-backed profiling, reporting, XLSX ingestion, and LLM Gateway foundations are implemented and tested (**30 unit tests passing**, `ruff` clean):

### Implemented
- **`data-profiling` (`src/aae/data/`)**: Deterministic CSV (`profile_csv`) and Excel `.xlsx` (`profile_excel` via `openpyxl>=3.1.5`, `read_only=True, data_only=True`, `sheet_name` selection, empty-sheet and cached formula-value handling) powered internally by Pandas (`>=3.1`) and returning frozen `@dataclass` models (`DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`) with zero `pd.DataFrame` leakage outside `aae/data/`. Includes quality checks for `empty_dataset`, `duplicate_rows`, `missing_values`, `high_missing_rate` (> 20%), `constant_column`, `possible_id_column` (integer/string, all unique non-null), and Tukey IQR `outliers_detected` (excluding booleans, ID columns, `< 4` non-null columns, and `IQR == 0`).
- **`cli-reporting` (`src/aae/reporting/`, `src/aae/cli.py`)**: Deterministic JSON and Markdown report renderers (`profile_to_dict`, `render_json`, `render_markdown`) and thin stdlib `argparse` CLI registered as `aae` (including `.xlsx` routing and `--sheet`).
- **`llm-gateway` (`src/aae/llm/`)**: Provider-agnostic, privacy-gated gateway (`LLMGateway`, `LLMProvider` protocol, `DisabledProvider`) with strict allowlist sanitization (only aggregate metadata and quality issues; raw rows and unexpected keys are stripped), `allow_external=False` default gating for external providers, structured `UsageRecord` audit metadata, and deterministic fallback on disabled/blocked/error/timeout paths.
- **OpenSpec (`openspec/`)**: Spec-driven workflow (`schema: spec-driven`) with archived changes under `openspec/changes/archive/` and active specs under `openspec/specs/` (`data-profiling`: 12, `cli-reporting`: 4, `llm-gateway`: 4).

### Planned Next
- **`ollama-adapter`**: Local HTTP adapter for Ollama (`is_external=False`) inside `LLMGateway` plus opt-in `--summarize` flag in `aae profile`.
- Database connectors (PostgreSQL, MySQL), REST API ingestion, FastAPI backend, SQL engine (SQLAlchemy, SQLGlot), Pandera validation, LangGraph orchestration, visualization, and MCP.

## Project Structure

```text
autonomous-analytics-engineer/
├── src/
│   └── aae/
│       ├── __init__.py
│       ├── cli.py
│       ├── data/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   └── profiler.py
│       ├── reporting/
│       │   ├── __init__.py
│       │   └── renderer.py
│       └── llm/
│           ├── __init__.py
│           ├── gateway.py
│           ├── models.py
│           └── sanitizer.py
├── tests/
│   └── unit/
│       ├── test_cli.py
│       ├── test_excel_profiler.py
│       ├── test_llm_gateway.py
│       └── test_profiler.py
├── examples/
│   └── profile_sample_csv.py
├── openspec/
│   ├── config.yaml
│   ├── specs/
│   └── changes/
│       └── archive/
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

Profile a CSV or XLSX sheet via CLI:

```bash
aae profile path/to/data.csv --format md
aae profile path/to/data.csv --format json --out out/profile.json
aae profile path/to/workbook.xlsx --sheet Sales --format md
```

Run the sample Python example:

```bash
python examples/profile_sample_csv.py
```

Run tests and linter:

```bash
pytest
ruff check .
```
