"""End-to-end Cookie Cats demo: CSV -> SQLite -> read-only SQL -> A/B & retention."""

import argparse
import csv
import json
import sqlite3
import tempfile
from pathlib import Path

from aae.cli import main as cli_main

DEFAULT_CSV_PATH = Path(r"C:\my_projects\cookie-cats-ab-test\data\players.csv")


def load_players_csv_into_sqlite(csv_path: Path, db_path: Path) -> int:
    """Load Cookie Cats players CSV into a temporary SQLite table."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Cookie Cats CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [
            (
                int(row["userid"]),
                row["version"],
                float(row["sum_gamerounds"]) if row["sum_gamerounds"] != "" else None,
                int(row["retention_1"]) if row["retention_1"] != "" else None,
                int(row["retention_7"]) if row["retention_7"] != "" else None,
            )
            for row in reader
        ]

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS players")
        conn.execute(
            "CREATE TABLE players ("
            "userid INTEGER, version TEXT, sum_gamerounds REAL, "
            "retention_1 INTEGER, retention_7 INTEGER)"
        )
        conn.executemany("INSERT INTO players VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()
    return len(rows)


def run_cookie_cats_e2e(csv_path: Path, out_dir: Path) -> dict[str, Path]:
    """Run read-only SQL, A/B, and retention CLI reports on a temporary SQLite DB."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ab_json = out_dir / "cookie_cats_ab.json"
    ab_md = out_dir / "cookie_cats_ab.md"
    ret_json = out_dir / "cookie_cats_retention.json"
    ret_md = out_dir / "cookie_cats_retention.md"
    sql_md = out_dir / "cookie_cats_sample_sql.md"

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "cookie_cats.db"
        row_count = load_players_csv_into_sqlite(csv_path, db_path)

        select_sql = (
            "SELECT version, sum_gamerounds, retention_1, retention_7 FROM players"
        )
        cli_main(
            [
                "sql",
                "--db",
                str(db_path),
                "--query",
                "SELECT userid, version, sum_gamerounds, retention_1, retention_7 "
                "FROM players ORDER BY sum_gamerounds DESC LIMIT 5",
                "--format",
                "md",
                "--out",
                str(sql_md),
            ]
        )
        for fmt, target in (("json", ab_json), ("md", ab_md)):
            code = cli_main(
                [
                    "ab",
                    "--db",
                    str(db_path),
                    "--sql",
                    select_sql,
                    "--max-rows",
                    str(max(1000, row_count + 10)),
                    "--group-col",
                    "version",
                    "--control",
                    "gate_30",
                    "--treatment",
                    "gate_40",
                    "--prop-metrics",
                    "retention_1,retention_7",
                    "--cont-metrics",
                    "sum_gamerounds",
                    "--correction",
                    "holm",
                    "--format",
                    fmt,
                    "--out",
                    str(target),
                ]
            )
            if code != 0:
                raise RuntimeError(f"aae ab ({fmt}) failed with exit code {code}")

        for fmt, target in (("json", ret_json), ("md", ret_md)):
            code = cli_main(
                [
                    "retention",
                    "--db",
                    str(db_path),
                    "--sql",
                    select_sql,
                    "--max-rows",
                    str(max(1000, row_count + 10)),
                    "--flag-cols",
                    "D1=retention_1,D7=retention_7",
                    "--cohort-col",
                    "version",
                    "--format",
                    fmt,
                    "--out",
                    str(target),
                ]
            )
            if code != 0:
                raise RuntimeError(
                    f"aae retention ({fmt}) failed with exit code {code}"
                )

    return {
        "sql_md": sql_md,
        "ab_json": ab_json,
        "ab_md": ab_md,
        "ret_json": ret_json,
        "ret_md": ret_md,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run end-to-end Cookie Cats SQLite -> AAE CLI demo."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help="Path to Cookie Cats players.csv.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Directory for generated reports (uses a temporary dir if omitted).",
    )
    args = parser.parse_args()

    if args.out_dir is not None:
        artifacts = run_cookie_cats_e2e(args.csv, args.out_dir)
        ab_payload = json.loads(artifacts["ab_json"].read_text(encoding="utf-8"))
        _print_summary(ab_payload, artifacts)
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        artifacts = run_cookie_cats_e2e(args.csv, Path(tmpdir))
        ab_payload = json.loads(artifacts["ab_json"].read_text(encoding="utf-8"))
        _print_summary(ab_payload, artifacts)
    return 0


def _print_summary(ab_payload: dict[str, object], artifacts: dict[str, Path]) -> None:
    srm = ab_payload["srm"]
    assert isinstance(srm, dict)
    print(f"SRM status: {srm['status']} (p={srm['p_value']:.4f})")
    print(f"Experiment flags: {ab_payload['flags']}")
    print("Generated artifacts:", ", ".join(p.name for p in artifacts.values()))


if __name__ == "__main__":
    raise SystemExit(main())
