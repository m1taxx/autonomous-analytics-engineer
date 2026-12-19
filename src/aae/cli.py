"""Thin command-line interface for Autonomous Analytics Engineer (AAE)."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from aae.data import profile_csv, profile_excel
from aae.llm import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    LLMGateway,
    OllamaProvider,
    SummaryResult,
)
from aae.reporting import profile_to_dict, render_json, render_markdown


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="aae",
        description="Autonomous Analytics Engineer CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    profile_parser = subparsers.add_parser(
        "profile",
        help="Profile a CSV or XLSX dataset and output a Markdown or JSON report.",
    )
    profile_parser.add_argument(
        "path",
        help="Path to the input UTF-8 CSV or XLSX file.",
    )
    profile_parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
    )
    profile_parser.add_argument(
        "--sheet",
        default=None,
        help="Sheet name or 0-based index for XLSX files (default: first sheet).",
    )
    profile_parser.add_argument(
        "--summarize",
        action="store_true",
        help="Generate an AI summary using the local Ollama adapter (opt-in).",
    )
    profile_parser.add_argument(
        "--ollama-url",
        default=DEFAULT_OLLAMA_URL,
        help="Base URL for the local Ollama daemon.",
    )
    profile_parser.add_argument(
        "--model",
        default=DEFAULT_OLLAMA_MODEL,
        help=f"Ollama model name (default: {DEFAULT_OLLAMA_MODEL}).",
    )
    profile_parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
    )
    return parser


def _summary_to_dict(result: SummaryResult) -> dict[str, object]:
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


def _append_markdown_summary(markdown: str, result: SummaryResult) -> str:
    lines = [markdown.rstrip(), "", "## AI Summary", ""]
    if result.used_fallback:
        reason = result.fallback_reason or "LLM unavailable."
        lines.append(f"> *Deterministic fallback used ({reason})*")
        lines.append("")
    lines.append(result.summary)
    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "profile":
        input_path = Path(args.path)
        try:
            if input_path.suffix.lower() == ".xlsx":
                sheet_name: str | int = 0 if args.sheet is None else args.sheet
                profile = profile_excel(input_path, sheet_name=sheet_name)
            else:
                profile = profile_csv(input_path)
        except (FileNotFoundError, UnicodeDecodeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if args.summarize:
            provider = OllamaProvider(model=args.model, base_url=args.ollama_url)
            summary_result = LLMGateway(provider).generate_summary(
                profile_to_dict(profile)
            )
            if args.output_format == "json":
                payload = profile_to_dict(profile)
                payload["summary"] = _summary_to_dict(summary_result)
                output = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
            else:
                output = _append_markdown_summary(
                    render_markdown(profile), summary_result
                )
        else:
            output = (
                render_json(profile)
                if args.output_format == "json"
                else render_markdown(profile)
            )

        if args.out is not None:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
