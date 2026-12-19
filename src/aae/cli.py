"""Thin command-line interface for Autonomous Analytics Engineer (AAE)."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from aae.analytics import (
    AnalyticsTable,
    compute_cohort_retention,
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
    table_from_query_result,
)
from aae.data import profile_csv, profile_excel
from aae.llm import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    LLMGateway,
    OllamaProvider,
    SummaryResult,
)
from aae.reporting import (
    ab_report_to_dict,
    profile_to_dict,
    render_ab_json,
    render_ab_markdown,
    render_json,
    render_markdown,
    render_query_json,
    render_query_markdown,
    render_retention_json,
    render_retention_markdown,
    retention_to_dict,
)
from aae.sql import (
    DEFAULT_MAX_ROWS,
    DEFAULT_TIMEOUT_S,
    SQLValidationError,
    execute_readonly_url,
)


def _split_csv_arg(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _parse_float_list(value: str | None, *, flag_name: str) -> tuple[float, ...] | None:
    if value is None:
        return None
    parts = _split_csv_arg(value)
    if not parts:
        raise ValueError(f"{flag_name} must contain at least one numeric value.")
    try:
        return tuple(float(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value in {flag_name}: {value!r}") from exc


def _parse_int_list(value: str, *, flag_name: str) -> tuple[int, ...]:
    parts = _split_csv_arg(value)
    if not parts:
        raise ValueError(f"{flag_name} must contain at least one integer value.")
    try:
        return tuple(int(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid integer value in {flag_name}: {value!r}") from exc


def _parse_flag_columns(value: str) -> dict[str, str] | tuple[str, ...]:
    parts = _split_csv_arg(value)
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


def _parse_sheet_arg(raw_sheet: str | None) -> str | int | None:
    if raw_sheet is None:
        return None
    if raw_sheet.isdigit():
        return int(raw_sheet)
    return raw_sheet


def _normalize_db_url(raw_db: str) -> str:
    if "://" in raw_db:
        return raw_db
    return f"sqlite:///{raw_db}"


def _load_analytics_input(args: argparse.Namespace) -> AnalyticsTable:
    has_path = args.path is not None
    has_db = args.db is not None
    has_sql = args.sql is not None

    if has_path and (has_db or has_sql):
        raise ValueError("Provide either a file path or --db/--sql, not both.")
    if has_db != has_sql:
        raise ValueError("Both --db and --sql are required for SQL input mode.")
    if has_path:
        return load_analytics_table(args.path, sheet_name=_parse_sheet_arg(args.sheet))
    if has_db and has_sql:
        result = execute_readonly_url(
            _normalize_db_url(args.db),
            args.sql,
            max_rows=args.max_rows,
            timeout_s=args.timeout,
        )
        return table_from_query_result(result, source_name=f"sql:{result.dialect}")
    raise ValueError("Provide either an input file path or --db and --sql.")


def _write_output(output: str, out_path: str | None) -> None:
    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)


def _add_summarize_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--summarize",
        action="store_true",
        help="Generate an AI summary using the local Ollama adapter (opt-in).",
    )
    subparser.add_argument(
        "--ollama-url",
        default=DEFAULT_OLLAMA_URL,
        help="Base URL for the local Ollama daemon.",
    )
    subparser.add_argument(
        "--model",
        default=DEFAULT_OLLAMA_MODEL,
        help=f"Ollama model name (default: {DEFAULT_OLLAMA_MODEL}).",
    )


def _add_sql_source_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--db",
        default=None,
        help="SQLite file path or read-only DATABASE_URL (sqlite:/// / postgresql://).",
    )
    subparser.add_argument(
        "--sql",
        default=None,
        help="Read-only SELECT query to load analytics input rows.",
    )
    subparser.add_argument(
        "--max-rows",
        type=int,
        default=DEFAULT_MAX_ROWS,
        help=f"Maximum rows fetched from SQL (default: {DEFAULT_MAX_ROWS}).",
    )
    subparser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help=f"SQL query timeout in seconds (default: {DEFAULT_TIMEOUT_S}).",
    )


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
    _add_summarize_args(profile_parser)
    profile_parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
    )

    ab_parser = subparsers.add_parser(
        "ab",
        help="Evaluate an A/B experiment from a CSV/XLSX file or read-only SQL query.",
    )
    ab_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Optional path to the input CSV or XLSX file.",
    )
    _add_sql_source_args(ab_parser)
    ab_parser.add_argument(
        "--group-col",
        required=True,
        help="Column containing experiment variant names.",
    )
    ab_parser.add_argument("--control", required=True, help="Control variant name.")
    ab_parser.add_argument("--treatment", required=True, help="Treatment variant name.")
    ab_parser.add_argument(
        "--prop-metrics",
        default=None,
        help="Comma-separated binary metric columns (e.g. retention_1,retention_7).",
    )
    ab_parser.add_argument(
        "--cont-metrics",
        default=None,
        help="Comma-separated continuous metric columns (e.g. sum_gamerounds).",
    )
    ab_parser.add_argument(
        "--expected-ratio",
        default=None,
        help="Comma-separated expected group ratio (e.g. 0.5,0.5).",
    )
    ab_parser.add_argument(
        "--alpha",
        type=float,
        default=0.05,
        help="Significance level alpha (default: 0.05).",
    )
    ab_parser.add_argument(
        "--correction",
        choices=("holm", "bonferroni"),
        default="holm",
        help="Multiple-testing correction method (default: holm).",
    )
    ab_parser.add_argument(
        "--sheet",
        default=None,
        help="Sheet name or 0-based index for XLSX files.",
    )
    ab_parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
    )
    _add_summarize_args(ab_parser)
    ab_parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
    )

    ret_parser = subparsers.add_parser(
        "retention",
        help="Compute retention or cohort report from CSV/XLSX or read-only SQL query.",
    )
    ret_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Optional path to the input CSV or XLSX file.",
    )
    _add_sql_source_args(ret_parser)
    ret_parser.add_argument(
        "--flag-cols",
        default=None,
        help="Comma-separated binary columns or label=col pairs (e.g. D1=retention_1).",
    )
    ret_parser.add_argument(
        "--user-col",
        default=None,
        help="User ID column for event/offset cohort retention mode.",
    )
    ret_parser.add_argument(
        "--cohort-col",
        default=None,
        help="Optional cohort column (required in event/offset mode).",
    )
    ret_parser.add_argument(
        "--event-col",
        default=None,
        help="Event date column for cohort retention mode.",
    )
    ret_parser.add_argument(
        "--offset-col",
        default=None,
        help="Integer day/period offset column for cohort retention mode.",
    )
    ret_parser.add_argument(
        "--windows",
        default="1,7",
        help="Comma-separated integer retention windows (default: 1,7).",
    )
    ret_parser.add_argument(
        "--expected-cohorts",
        default=None,
        help="Comma-separated cohort keys to include even if empty.",
    )
    ret_parser.add_argument(
        "--sheet",
        default=None,
        help="Sheet name or 0-based index for XLSX files.",
    )
    ret_parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
    )
    _add_summarize_args(ret_parser)
    ret_parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
    )

    sql_parser = subparsers.add_parser(
        "sql",
        help="Execute a validated read-only SELECT query against SQLite or PostgreSQL.",
    )
    sql_parser.add_argument(
        "--db",
        required=True,
        help="SQLite file path or read-only DATABASE_URL (sqlite:/// / postgresql://).",
    )
    sql_parser.add_argument(
        "--query",
        required=True,
        help="Read-only SELECT query to execute.",
    )
    sql_parser.add_argument(
        "--max-rows",
        type=int,
        default=DEFAULT_MAX_ROWS,
        help=f"Maximum rows returned (default: {DEFAULT_MAX_ROWS}).",
    )
    sql_parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help=f"Query timeout in seconds (default: {DEFAULT_TIMEOUT_S}).",
    )
    sql_parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
    )
    sql_parser.add_argument(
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


def _run_profile(args: argparse.Namespace) -> int:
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

    _write_output(output, args.out)
    return 0


def _run_ab(args: argparse.Namespace) -> int:
    try:
        table = _load_analytics_input(args)
        prop_metrics = _split_csv_arg(args.prop_metrics)
        cont_metrics = _split_csv_arg(args.cont_metrics)
        expected_ratio = _parse_float_list(
            args.expected_ratio,
            flag_name="--expected-ratio",
        )
        report = evaluate_ab_experiment(
            table,
            group_column=args.group_col,
            control_group=args.control,
            treatment_group=args.treatment,
            proportion_metrics=prop_metrics,
            continuous_metrics=cont_metrics,
            expected_ratio=expected_ratio,
            alpha=args.alpha,
            correction_method=args.correction,
        )
    except (
        FileNotFoundError,
        UnicodeDecodeError,
        ValueError,
        SQLValidationError,
        TimeoutError,
        RuntimeError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.summarize:
        provider = OllamaProvider(model=args.model, base_url=args.ollama_url)
        summary_result = LLMGateway(provider).generate_ab_summary(
            ab_report_to_dict(report)
        )
        if args.output_format == "json":
            payload = ab_report_to_dict(report)
            payload["summary"] = _summary_to_dict(summary_result)
            output = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        else:
            output = _append_markdown_summary(
                render_ab_markdown(report), summary_result
            )
    else:
        output = (
            render_ab_json(report)
            if args.output_format == "json"
            else render_ab_markdown(report)
        )
    _write_output(output, args.out)
    return 0


def _run_retention(args: argparse.Namespace) -> int:
    has_flags = args.flag_cols is not None
    has_event_mode = any(
        val is not None for val in (args.user_col, args.event_col, args.offset_col)
    )
    try:
        if has_flags and has_event_mode:
            raise ValueError(
                "Use either --flag-cols or --user-col with --event-col/--offset-col, "
                "not both."
            )
        if not has_flags and not has_event_mode:
            raise ValueError(
                "Specify either --flag-cols or --user-col with --cohort-col and "
                "--event-col/--offset-col."
            )

        table = _load_analytics_input(args)
        expected_cohorts = _split_csv_arg(args.expected_cohorts) or None

        if has_flags:
            flag_cols = _parse_flag_columns(args.flag_cols)
            report = compute_retention_from_flags(
                table,
                flag_cols,
                cohort_column=args.cohort_col,
                expected_cohorts=expected_cohorts,
            )
        else:
            if not args.user_col or not args.cohort_col:
                raise ValueError(
                    "--user-col and --cohort-col are required in event/offset mode."
                )
            windows = _parse_int_list(args.windows, flag_name="--windows")
            report = compute_cohort_retention(
                table,
                user_column=args.user_col,
                cohort_column=args.cohort_col,
                event_column=args.event_col,
                offset_column=args.offset_col,
                windows=windows,
                expected_cohorts=expected_cohorts,
            )
    except (
        FileNotFoundError,
        UnicodeDecodeError,
        ValueError,
        SQLValidationError,
        TimeoutError,
        RuntimeError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.summarize:
        provider = OllamaProvider(model=args.model, base_url=args.ollama_url)
        summary_result = LLMGateway(provider).generate_retention_summary(
            retention_to_dict(report)
        )
        if args.output_format == "json":
            payload = retention_to_dict(report)
            payload["summary"] = _summary_to_dict(summary_result)
            output = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        else:
            output = _append_markdown_summary(
                render_retention_markdown(report), summary_result
            )
    else:
        output = (
            render_retention_json(report)
            if args.output_format == "json"
            else render_retention_markdown(report)
        )
    _write_output(output, args.out)
    return 0


def _run_sql(args: argparse.Namespace) -> int:
    try:
        result = execute_readonly_url(
            _normalize_db_url(args.db),
            args.query,
            max_rows=args.max_rows,
            timeout_s=args.timeout,
        )
    except (
        FileNotFoundError,
        ValueError,
        SQLValidationError,
        TimeoutError,
        RuntimeError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    output = (
        render_query_json(result)
        if args.output_format == "json"
        else render_query_markdown(result)
    )
    _write_output(output, args.out)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "profile":
        return _run_profile(args)
    if args.command == "ab":
        return _run_ab(args)
    if args.command == "retention":
        return _run_retention(args)
    if args.command == "sql":
        return _run_sql(args)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
