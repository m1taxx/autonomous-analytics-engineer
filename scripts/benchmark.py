"""Reproducible performance benchmarks for AAE's deterministic pipeline."""

from __future__ import annotations

import argparse
import csv
import gc
import os
import platform
import random
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aae import __version__
from aae.analytics import (
    compute_retention_from_flags,
    evaluate_ab_experiment,
    load_analytics_table,
)
from aae.data import profile_csv
from aae.validation import schema_from_dict, validate_table_schema

DEFAULT_ROW_COUNTS: tuple[int, ...] = (100_000, 1_000_000)
DEFAULT_SEED = 42

BENCHMARK_SCHEMA: dict[str, Any] = {
    "name": "synthetic_benchmark",
    "strict_columns": True,
    "columns": [
        {"name": "user_id", "dtype": "int", "nullable": False, "unique": True},
        {
            "name": "version",
            "dtype": "str",
            "nullable": False,
            "allowed_values": ["control", "treatment"],
        },
        {
            "name": "retention_1",
            "dtype": "int",
            "nullable": False,
            "allowed_values": [0, 1],
        },
        {
            "name": "retention_7",
            "dtype": "int",
            "nullable": False,
            "allowed_values": [0, 1],
        },
        {"name": "score", "dtype": "float", "nullable": True, "min_value": 0.0},
    ],
}


@dataclass(frozen=True)
class StageResult:
    """Measured duration and peak traced Python memory for one pipeline stage."""

    rows: int
    stage: str
    seconds: float
    peak_mib: float
    detail: str


def generate_synthetic_csv(
    path: Path, row_count: int, *, seed: int = DEFAULT_SEED
) -> int:
    """Write a deterministic synthetic analytics CSV and return its byte size."""
    if row_count <= 0:
        raise ValueError("row_count must be positive.")

    rng = random.Random(seed)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["user_id", "version", "retention_1", "retention_7", "score"])
        for user_id in range(1, row_count + 1):
            is_treatment = rng.random() >= 0.5
            version = "treatment" if is_treatment else "control"
            ret_1_prob = 0.44 if is_treatment else 0.45
            ret_7_prob = 0.18 if is_treatment else 0.19
            ret_1 = 1 if rng.random() < ret_1_prob else 0
            ret_7 = (
                1 if (ret_1 == 1 and rng.random() < (ret_7_prob / ret_1_prob)) else 0
            )
            if rng.random() < 0.02:
                score = ""
            else:
                # Skewed non-negative engagement metric similar to gaming telemetry.
                score = f"{round(rng.expovariate(1 / 25.0), 2)}"
            writer.writerow([user_id, version, ret_1, ret_7, score])
    return path.stat().st_size


def _measure(func: Callable[[], Any]) -> tuple[Any, float, float]:
    """Run ``func`` and return ``(result, wall_seconds, peak_mib)``."""
    gc.collect()
    tracemalloc.start()
    start = time.perf_counter()
    try:
        result = func()
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        elapsed = time.perf_counter() - start
        tracemalloc.stop()
    return result, elapsed, peak_bytes / (1024 * 1024)


def run_benchmark_for_rows(
    row_count: int,
    *,
    seed: int = DEFAULT_SEED,
    include_continuous: bool = True,
) -> tuple[int, list[StageResult]]:
    """Generate a temporary CSV of ``row_count`` rows and benchmark all core stages."""
    schema = schema_from_dict(BENCHMARK_SCHEMA)
    results: list[StageResult] = []

    with tempfile.TemporaryDirectory(prefix=f"aae_bench_{row_count}_") as tmp_dir:
        csv_path = Path(tmp_dir) / f"synthetic_{row_count}.csv"
        file_bytes = generate_synthetic_csv(csv_path, row_count, seed=seed)

        profile, sec, peak = _measure(lambda: profile_csv(csv_path))
        results.append(
            StageResult(
                rows=row_count,
                stage="Profiling (`profile_csv`)",
                seconds=sec,
                peak_mib=peak,
                detail=f"{profile.info.rows:,} rows, {len(profile.issues)} issues",
            )
        )

        table, sec, peak = _measure(lambda: load_analytics_table(csv_path))
        results.append(
            StageResult(
                rows=row_count,
                stage="Load (`load_analytics_table`)",
                seconds=sec,
                peak_mib=peak,
                detail=f"{len(table.rows):,} rows in memory",
            )
        )

        validation, sec, peak = _measure(lambda: validate_table_schema(table, schema))
        results.append(
            StageResult(
                rows=row_count,
                stage="Validation (`validate_table_schema`)",
                seconds=sec,
                peak_mib=peak,
                detail=(
                    f"valid={validation.is_valid}, "
                    f"violations={len(validation.violations)}"
                ),
            )
        )

        cont_metrics = ("score",) if include_continuous else ()
        ab_report, sec, peak = _measure(
            lambda: evaluate_ab_experiment(
                table,
                group_column="version",
                control_group="control",
                treatment_group="treatment",
                proportion_metrics=("retention_1", "retention_7"),
                continuous_metrics=cont_metrics,
                alpha=0.05,
                correction_method="holm",
            )
        )
        results.append(
            StageResult(
                rows=row_count,
                stage="A/B Test (`evaluate_ab_experiment`)",
                seconds=sec,
                peak_mib=peak,
                detail=(
                    f"SRM={ab_report.srm.status}, "
                    f"props={len(ab_report.proportion_tests)}, "
                    f"cont={len(ab_report.continuous_tests)}"
                ),
            )
        )

        retention_report, sec, peak = _measure(
            lambda: compute_retention_from_flags(
                table,
                {"D1": "retention_1", "D7": "retention_7"},
                cohort_column="version",
            )
        )
        results.append(
            StageResult(
                rows=row_count,
                stage="Retention (`compute_retention_from_flags`)",
                seconds=sec,
                peak_mib=peak,
                detail=(
                    f"{retention_report.total_users:,} users, "
                    f"{len(retention_report.cohorts)} cohorts"
                ),
            )
        )

    return file_bytes, results


def render_markdown_report(
    benchmarks: Sequence[tuple[int, int, Sequence[StageResult]]],
    *,
    seed: int = DEFAULT_SEED,
    include_continuous: bool = True,
) -> str:
    """Format benchmark results into a reproducible Markdown report."""
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    cpu_count = os.cpu_count() or 1
    cont_label = "enabled" if include_continuous else "disabled"
    py_ver = platform.python_version()
    py_impl = platform.python_implementation()
    lines: list[str] = [
        "# Performance Benchmarks",
        "",
        "Reproducible baseline timings and peak Python memory allocations "
        "(`tracemalloc`) for Autonomous Analytics Engineer (AAE)'s "
        "deterministic core pipeline.",
        "",
        "## Environment",
        "",
        f"- **Date:** {generated_at}",
        f"- **AAE version:** `{__version__}`",
        f"- **Python:** `{py_ver}` ({py_impl})",
        f"- **OS:** `{platform.system()} {platform.release()}` ({platform.machine()})",
        f"- **Logical CPUs:** `{cpu_count}`",
        f"- **Synthetic seed:** `{seed}`",
        f"- **Continuous metric (Mann-Whitney U):** `{cont_label}`",
        "",
        "## How to Reproduce",
        "",
        "```bash",
        "python scripts/benchmark.py --rows 100000 1000000 --seed 42 "
        "--out BENCHMARKS.md",
        "```",
        "",
        "Synthetic CSV files are generated inside a temporary directory and "
        "deleted automatically after each dataset run. No UI or analytics "
        "core code was modified.",
        "",
        "## Synthetic Dataset Schema",
        "",
        "- `user_id` (`int`, unique, non-null)",
        "- `version` (`str`: `control` / `treatment`, ~50/50 split)",
        "- `retention_1` (`int`: `0` / `1`)",
        "- `retention_7` (`int`: `0` / `1`, conditional on `retention_1 == 1`)",
        "- `score` (`float`, ~2% missing, skewed exponential distribution)",
        "",
        "## Results",
        "",
    ]

    for row_count, file_bytes, stage_results in benchmarks:
        size_mib = file_bytes / (1024 * 1024)
        total_seconds = sum(item.seconds for item in stage_results)
        max_peak_mib = max((item.peak_mib for item in stage_results), default=0.0)
        lines.extend(
            [
                f"### {row_count:,} rows ({size_mib:.2f} MiB CSV)",
                "",
                "| Stage | Time (s) | Peak RAM (MiB) | Notes |",
                "| --- | ---: | ---: | --- |",
            ]
        )
        for item in stage_results:
            row_line = (
                f"| {item.stage} | {item.seconds:.3f} | "
                f"{item.peak_mib:.2f} | {item.detail} |"
            )
            lines.append(row_line)
        total_line = (
            f"| **Total (sum of stages)** | **{total_seconds:.3f}** | "
            f"**{max_peak_mib:.2f} (max)** | — |"
        )
        lines.extend([total_line, ""])

    lines.extend(
        [
            "## Methodology Notes",
            "",
            "- Wall-clock times are measured with `time.perf_counter()` per stage.",
            "- Peak memory reflects Python heap allocations tracked by "
            "`tracemalloc` within each stage after `gc.collect()`, not total "
            "OS process RSS (Pandas/NumPy C allocations outside Python's "
            "allocator are excluded by `tracemalloc`).",
            "- `load_analytics_table` is measured separately from "
            "`evaluate_ab_experiment`, `validate_table_schema`, and "
            "`compute_retention_from_flags` because those three stages operate "
            "on the in-memory `AnalyticsTable`.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run reproducible AAE performance benchmarks on synthetic CSV datasets."
        ),
    )
    parser.add_argument(
        "--rows",
        type=int,
        nargs="+",
        default=list(DEFAULT_ROW_COUNTS),
        help="One or more dataset row counts (default: 100000 1000000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Random seed for deterministic synthetic data generation (default: 42).",
    )
    parser.add_argument(
        "--no-continuous",
        action="store_true",
        help="Skip Mann-Whitney U continuous metric test in A/B benchmark.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write the Markdown benchmark report.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    include_continuous = not args.no_continuous
    benchmarks: list[tuple[int, int, list[StageResult]]] = []

    for row_count in args.rows:
        print(f"Benchmarking {row_count:,} rows...", file=sys.stderr, flush=True)
        file_bytes, results = run_benchmark_for_rows(
            row_count,
            seed=args.seed,
            include_continuous=include_continuous,
        )
        benchmarks.append((row_count, file_bytes, results))

    report = render_markdown_report(
        benchmarks,
        seed=args.seed,
        include_continuous=include_continuous,
    )
    if args.out is not None:
        args.out.write_text(report, encoding="utf-8")
        print(f"Wrote benchmark report to {args.out}", file=sys.stderr)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
