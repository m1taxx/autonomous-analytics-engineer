"""Thin command-line interface for Autonomous Analytics Engineer (AAE)."""

import argparse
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
from aae.cli_helpers import (
    CLI_ERRORS,
    normalize_db_url,
    parse_flag_columns,
    parse_float_list,
    parse_int_list,
    parse_sheet_arg,
    print_cli_error,
    render_with_optional_summary,
    split_csv_arg,
    write_output,
)
from aae.data import profile_csv, profile_excel
from aae.llm import DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL, OllamaProvider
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
    render_validation_json,
    render_validation_markdown,
    retention_to_dict,
)
from aae.sql import (
    DEFAULT_MAX_ROWS,
    DEFAULT_TIMEOUT_S,
    SQLValidationError,
    execute_readonly_url,
)
from aae.validation import load_table_schema, validate_table_schema

_HANDLED_ERRORS = (*CLI_ERRORS, SQLValidationError)


def _load_analytics_input(args: argparse.Namespace) -> AnalyticsTable:
    has_path = args.path is not None
    has_db = args.db is not None
    has_sql = args.sql is not None

    if has_path and (has_db or has_sql):
        raise ValueError("Provide either a file path or --db/--sql, not both.")
    if has_db != has_sql:
        raise ValueError("Both --db and --sql are required for SQL input mode.")
    if has_path:
        return load_analytics_table(args.path, sheet_name=parse_sheet_arg(args.sheet))
    if has_db and has_sql:
        result = execute_readonly_url(
            normalize_db_url(args.db),
            args.sql,
            max_rows=args.max_rows,
            timeout_s=args.timeout,
        )
        return table_from_query_result(result, source_name=f"sql:{result.dialect}")
    raise ValueError("Provide either an input file path or --db and --sql.")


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


def _add_output_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Report format (default: md).",
    )
    subparser.add_argument(
        "--out",
        default=None,
        help="Optional output file path. Writes to stdout when omitted.",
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
        "--sheet",
        default=None,
        help="Sheet name or 0-based index for XLSX files (default: first sheet).",
    )
    _add_summarize_args(profile_parser)
    _add_output_args(profile_parser)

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
    _add_summarize_args(ab_parser)
    _add_output_args(ab_parser)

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
    _add_summarize_args(ret_parser)
    _add_output_args(ret_parser)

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
    _add_output_args(sql_parser)

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate a CSV/XLSX file or read-only SQL query against a JSON schema.",
    )
    validate_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Optional path to the input CSV or XLSX file.",
    )
    _add_sql_source_args(validate_parser)
    validate_parser.add_argument(
        "--schema",
        required=True,
        help="Path to the declarative UTF-8 JSON schema file.",
    )
    validate_parser.add_argument(
        "--sheet",
        default=None,
        help="Sheet name or 0-based index for XLSX files.",
    )
    _add_output_args(validate_parser)
    return parser


def _run_profile(args: argparse.Namespace) -> int:
    input_path = Path(args.path)
    try:
        if input_path.suffix.lower() == ".xlsx":
            sheet_name: str | int = 0 if args.sheet is None else args.sheet
            profile = profile_excel(input_path, sheet_name=sheet_name)
        else:
            profile = profile_csv(input_path)
    except _HANDLED_ERRORS as exc:
        return print_cli_error(exc)

    output = render_with_optional_summary(
        output_format=args.output_format,
        summarize=args.summarize,
        model=args.model,
        ollama_url=args.ollama_url,
        to_dict_fn=lambda: profile_to_dict(profile),
        render_json_fn=lambda: render_json(profile),
        render_md_fn=lambda: render_markdown(profile),
        gateway_method="generate_summary",
        provider_cls=OllamaProvider,
    )
    write_output(output, args.out)
    return 0


def _run_ab(args: argparse.Namespace) -> int:
    try:
        table = _load_analytics_input(args)
        report = evaluate_ab_experiment(
            table,
            group_column=args.group_col,
            control_group=args.control,
            treatment_group=args.treatment,
            proportion_metrics=split_csv_arg(args.prop_metrics),
            continuous_metrics=split_csv_arg(args.cont_metrics),
            expected_ratio=parse_float_list(
                args.expected_ratio, flag_name="--expected-ratio"
            ),
            alpha=args.alpha,
            correction_method=args.correction,
        )
    except _HANDLED_ERRORS as exc:
        return print_cli_error(exc)

    output = render_with_optional_summary(
        output_format=args.output_format,
        summarize=args.summarize,
        model=args.model,
        ollama_url=args.ollama_url,
        to_dict_fn=lambda: ab_report_to_dict(report),
        render_json_fn=lambda: render_ab_json(report),
        render_md_fn=lambda: render_ab_markdown(report),
        gateway_method="generate_ab_summary",
        provider_cls=OllamaProvider,
    )
    write_output(output, args.out)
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
        expected_cohorts = split_csv_arg(args.expected_cohorts) or None

        if has_flags:
            report = compute_retention_from_flags(
                table,
                parse_flag_columns(args.flag_cols),
                cohort_column=args.cohort_col,
                expected_cohorts=expected_cohorts,
            )
        else:
            if not args.user_col or not args.cohort_col:
                raise ValueError(
                    "--user-col and --cohort-col are required in event/offset mode."
                )
            report = compute_cohort_retention(
                table,
                user_column=args.user_col,
                cohort_column=args.cohort_col,
                event_column=args.event_col,
                offset_column=args.offset_col,
                windows=parse_int_list(args.windows, flag_name="--windows"),
                expected_cohorts=expected_cohorts,
            )
    except _HANDLED_ERRORS as exc:
        return print_cli_error(exc)

    output = render_with_optional_summary(
        output_format=args.output_format,
        summarize=args.summarize,
        model=args.model,
        ollama_url=args.ollama_url,
        to_dict_fn=lambda: retention_to_dict(report),
        render_json_fn=lambda: render_retention_json(report),
        render_md_fn=lambda: render_retention_markdown(report),
        gateway_method="generate_retention_summary",
        provider_cls=OllamaProvider,
    )
    write_output(output, args.out)
    return 0


def _run_sql(args: argparse.Namespace) -> int:
    try:
        result = execute_readonly_url(
            normalize_db_url(args.db),
            args.query,
            max_rows=args.max_rows,
            timeout_s=args.timeout,
        )
    except _HANDLED_ERRORS as exc:
        return print_cli_error(exc)

    output = (
        render_query_json(result)
        if args.output_format == "json"
        else render_query_markdown(result)
    )
    write_output(output, args.out)
    return 0


def _run_validate(args: argparse.Namespace) -> int:
    try:
        schema = load_table_schema(args.schema)
        table = _load_analytics_input(args)
        report = validate_table_schema(table, schema)
    except _HANDLED_ERRORS as exc:
        return print_cli_error(exc)

    output = (
        render_validation_json(report)
        if args.output_format == "json"
        else render_validation_markdown(report)
    )
    write_output(output, args.out)
    return 0 if report.is_valid else 1


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    handlers = {
        "profile": _run_profile,
        "ab": _run_ab,
        "retention": _run_retention,
        "sql": _run_sql,
        "validate": _run_validate,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
