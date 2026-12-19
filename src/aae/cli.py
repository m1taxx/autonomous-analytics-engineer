"""Thin command-line interface for Autonomous Analytics Engineer (AAE)."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from aae.data import profile_csv, profile_excel
from aae.reporting import render_json, render_markdown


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
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
    )
    return parser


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
