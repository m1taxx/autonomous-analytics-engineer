# Autonomous Analytics Engineer (AAE)

Open-source platform for automating analytics and data engineering workflows with controlled autonomy.

**Core principle:** the LLM plans workflows and interprets results; deterministic tools (Python, Pandas, SQL, profiling/validation libraries) perform all calculations.

## Current Status

Core OpenSpec-backed profiling, XLSX ingestion, deterministic CLI reporting, privacy-gated LLM Gateway, and local Ollama adapter are implemented and tested (**39 unit tests passing**, `ruff` clean):

### Implemented
- **`data-profiling` (`src/aae/data/`)**: Deterministic CSV (`profile_csv`) and Excel `.xlsx` (`profile_excel` via `openpyxl>=3.1.5`, `read_only=True, data_only=True`, `sheet_name` selection, empty-sheet and cached formula-value handling) powered internally by Pandas (`>=3.1`) and returning frozen `@dataclass` models (`DatasetInfo`, `NumericStats`, `ColumnProfile`, `QualityIssue`, `DatasetProfile`) with zero `pd.DataFrame` leakage outside `aae/data/`. Includes quality checks for `empty_dataset`, `duplicate_rows`, `missing_values`, `high_missing_rate` (> 20%), `constant_column`, `possible_id_column` (integer/string, all unique non-null), and Tukey IQR `outliers_detected` (excluding booleans, ID columns, `< 4` non-null columns, and `IQR == 0`).
- **`cli-reporting` (`src/aae/reporting/`, `src/aae/cli.py`)**: Deterministic JSON and Markdown report renderers (`profile_to_dict`, `render_json`, `render_markdown`) and thin stdlib `argparse` CLI registered as `aae` (including `.xlsx` routing, `--sheet`, and opt-in `--summarize` with `--ollama-url` / `--model`).
- **`llm-gateway` (`src/aae/llm/`)**: Provider-agnostic, privacy-gated gateway (`LLMGateway`, `LLMProvider` protocol, `DisabledProvider`, local `OllamaProvider`) with strict allowlist sanitization (only aggregate metadata and quality issues; raw rows and unexpected keys are stripped), `allow_external=False` default gating for external providers, structured `UsageRecord` audit metadata, and deterministic fallback on disabled/blocked/error/timeout/unreachable paths.
- **OpenSpec (`openspec/`)**: Spec-driven workflow (`schema: spec-driven`) with archived changes under `openspec/changes/archive/` and active specs under `openspec/specs/` (`data-profiling`: 12, `cli-reporting`: 5, `llm-gateway`: 5).

### Planned Next
- **`sql-engine`**: Read-only SQL execution layer (SQLite for local tests/demos, PostgreSQL via `DATABASE_URL` in read-only mode) with strict `SELECT`-only validation, enforced row limits, and frozen `@dataclass` results.
- **`analytics-metrics`**: Product metrics, retention/cohorts, and statistical A/B testing built on deterministic foundations.
- FastAPI backend, Pandera validation, LangGraph orchestration, visualization, and MCP.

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
│           ├── ollama.py
│           └── sanitizer.py
├── tests/
│   └── unit/
│       ├── test_cli.py
│       ├── test_excel_profiler.py
│       ├── test_llm_gateway.py
│       ├── test_ollama_provider.py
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
aae profile path/to/data.csv --format md --summarize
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
