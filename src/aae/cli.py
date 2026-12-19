"""Thin command-line interface for Autonomous Analytics Engineer (AAE)."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from aae.data import profile_csv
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
        help="Profile a CSV dataset and output a Markdown or JSON report.",
    )
    profile_parser.add_argument("path", help="Path to the input UTF-8 CSV file.")
    profile_parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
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
        try:
            profile = profile_csv(args.path)
        except (FileNotFoundError, UnicodeDecodeError) as exc:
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
