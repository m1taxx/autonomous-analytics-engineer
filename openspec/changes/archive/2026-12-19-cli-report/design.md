# Design

## Architectural Approach

Add two small, strictly separated layers using only Python standard library modules (`argparse`, `dataclasses`, `json`, `pathlib`, `sys`):

- `src/aae/reporting/renderer.py`:
  - `profile_to_dict(profile: DatasetProfile) -> dict[str, Any]` — explicit conversion (no hidden Pandas coupling).
  - `render_json(profile: DatasetProfile) -> str` — `json.dumps(profile_to_dict(profile), indent=2, ensure_ascii=False) + "\n"`.
  - `render_markdown(profile: DatasetProfile) -> str` — deterministic Markdown report with summary, column table (escaping `|` in column names if present), numeric stats formatting (`min / median / mean / max / std`), and quality issues list.
- `src/aae/reporting/__init__.py` — re-export `profile_to_dict`, `render_json`, `render_markdown`.
- `src/aae/cli.py`:
  - `build_parser() -> argparse.ArgumentParser` defining `aae profile <path> --format {md,json} --out <optional path>`.
  - `main(argv: Sequence[str] | None = None) -> int` — thin wrapper calling `profile_csv()` and the selected renderer, writing UTF-8 output to stdout or `--out` (creating parent dirs via `mkdir(parents=True, exist_ok=True)`), catching `FileNotFoundError` and `UnicodeDecodeError` and returning `1` with a concise `stderr` message.
- `pyproject.toml`:
  - Add `[project.scripts]` with `aae = "aae.cli:main"`.

## Key Decisions

1. **Zero new dependencies:** stdlib `argparse` and `json` are enough for a single subcommand and keep install fast on Python 3.15.2 / Windows / macOS.
2. **Explicit `profile_to_dict()` mapper:** keeps the serialization contract visible and testable rather than blindly relying on implicit conversions if models evolve.
3. **Strict layering:** `aae/reporting/` imports only `aae.data.models`; `aae/cli.py` wires `aae.data.profile_csv` and `aae.reporting`. Neither imports Pandas.
4. **Deterministic output:** no timestamps, absolute local paths, or random ordering inside rendered JSON/Markdown so outputs diff cleanly in Git.
5. **Default format `md`:** readable directly in terminal/GitHub/Obsidian while `--format json` serves machine/LLM consumption.

## Non-Goals

- Changing `src/aae/data/models.py` or `src/aae/data/profiler.py`.
- Adding Typer/Click/Rich dependencies.
- Generating LLM commentary or HTML/PDF reports.
