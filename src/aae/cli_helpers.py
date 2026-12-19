"""Shared parsing, output, error, and summary helpers for the AAE CLI."""

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aae.llm import LLMGateway, OllamaProvider, SummaryResult

CLI_ERRORS = (
    FileNotFoundError,
    UnicodeDecodeError,
    ValueError,
    TimeoutError,
    RuntimeError,
)


def split_csv_arg(value: str | None) -> tuple[str, ...]:
    """Split a comma-separated CLI argument into trimmed non-empty strings."""
    if not value:
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


def parse_float_list(value: str | None, *, flag_name: str) -> tuple[float, ...] | None:
    """Parse a comma-separated list of floats from a CLI option."""
    if value is None:
        return None
    parts = split_csv_arg(value)
    if not parts:
        raise ValueError(f"{flag_name} must contain at least one numeric value.")
    try:
        return tuple(float(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value in {flag_name}: {value!r}") from exc


def parse_int_list(value: str, *, flag_name: str) -> tuple[int, ...]:
    """Parse a comma-separated list of integers from a CLI option."""
    parts = split_csv_arg(value)
    if not parts:
        raise ValueError(f"{flag_name} must contain at least one integer value.")
    try:
        return tuple(int(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid integer value in {flag_name}: {value!r}") from exc


def parse_flag_columns(value: str) -> dict[str, str] | tuple[str, ...]:
    """Parse --flag-cols entries supporting plain names or label=column pairs."""
    parts = split_csv_arg(value)
    if not parts:
        raise ValueError("--flag-cols must contain at least one column.")
    if any("=" in part for part in parts):
        mapping: dict[str, str] = {}
        for part in parts:
            if "=" in part:
                label, col = part.split("=", 1)
                label = label.strip()
                col = col.strip()
                if not label or not col:
                    raise ValueError(
                        f"Invalid label=column entry in --flag-cols: {part!r}"
                    )
                mapping[label] = col
            else:
                mapping[part] = part
        return mapping
    return parts


def parse_sheet_arg(raw_sheet: str | None) -> str | int | None:
    """Parse --sheet as a 0-based int index when numeric, else sheet name."""
    if raw_sheet is None:
        return None
    if raw_sheet.isdigit():
        return int(raw_sheet)
    return raw_sheet


def normalize_db_url(raw_db: str) -> str:
    """Keep explicit DB URLs unchanged and wrap local file paths as sqlite:///."""
    if "://" in raw_db:
        return raw_db
    return f"sqlite:///{raw_db}"


def write_output(output: str, out_path: str | None) -> None:
    """Write rendered UTF-8 output to a file path or stdout."""
    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)


def print_cli_error(exc: Exception) -> int:
    """Print a consistent Error: message to stderr and return exit code 1."""
    print(f"Error: {exc}", file=sys.stderr)
    return 1


def summary_to_dict(result: SummaryResult) -> dict[str, object]:
    """Serialize a SummaryResult into a plain JSON-compatible dictionary."""
    return {
        "text": result.summary,
        "used_fallback": result.used_fallback,
        "fallback_reason": result.fallback_reason,
        "usage": {
            "provider": result.usage.provider,
            "model": result.usage.model,
            "latency_ms": result.usage.latency_ms,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "estimated_cost_usd": result.usage.estimated_cost_usd,
        },
    }


def append_markdown_summary(markdown: str, result: SummaryResult) -> str:
    """Append an AI Summary section (with fallback marker when used) to Markdown."""
    lines = [markdown.rstrip(), "", "## AI Summary", ""]
    if result.used_fallback:
        reason = result.fallback_reason or "LLM unavailable."
        lines.append(f"> *Deterministic fallback used ({reason})*")
        lines.append("")
    lines.append(result.summary)
    lines.append("")
    return "\n".join(lines)


def render_with_optional_summary(
    *,
    output_format: str,
    summarize: bool,
    model: str,
    ollama_url: str,
    to_dict_fn: Callable[[], dict[str, Any]],
    render_json_fn: Callable[[], str],
    render_md_fn: Callable[[], str],
    gateway_method: str,
    provider_cls: type[Any] = OllamaProvider,
) -> str:
    """Render JSON/Markdown output and optionally append an LLMGateway summary."""
    if not summarize:
        return render_json_fn() if output_format == "json" else render_md_fn()

    provider = provider_cls(model=model, base_url=ollama_url)
    gateway = LLMGateway(provider)
    summarize_fn = getattr(gateway, gateway_method)
    payload = to_dict_fn()
    summary_result: SummaryResult = summarize_fn(payload)

    if output_format == "json":
        enriched = dict(payload)
        enriched["summary"] = summary_to_dict(summary_result)
        return json.dumps(enriched, indent=2, ensure_ascii=False) + "\n"
    return append_markdown_summary(render_md_fn(), summary_result)
