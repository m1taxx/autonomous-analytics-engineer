"""Minimal runnable example demonstrating AAE CSV Data Profiling."""

from pathlib import Path
from tempfile import TemporaryDirectory

from aae.data import profile_csv

SAMPLE_CSV = """user_id,age,spend,is_active,country
1,25,120.50,True,UA
2,31,,True,UA
3,28,89.90,False,UA
4,,210.00,True,UA
1,25,120.50,True,UA
"""


def main() -> None:
    with TemporaryDirectory() as tmp_dir:
        csv_path = Path(tmp_dir) / "sample_users.csv"
        csv_path.write_text(SAMPLE_CSV, encoding="utf-8")

        profile = profile_csv(csv_path)

    print(
        f"Dataset: {profile.info.source_name} "
        f"({profile.info.rows} rows x {profile.info.columns} columns)"
    )
    print(f"Duplicate rows: {profile.duplicate_rows}\n")

    print("Columns:")
    for col in profile.columns:
        stats = ""
        if col.numeric_stats is not None:
            stats = (
                f" | min={col.numeric_stats.min}, "
                f"mean={col.numeric_stats.mean:.2f}, "
                f"max={col.numeric_stats.max}"
            )
        print(
            f"  - {col.name} ({col.dtype}): "
            f"missing={col.missing_count} ({col.missing_ratio:.1%}), "
            f"unique={col.unique_count}{stats}"
        )

    print("\nQuality Issues:")
    if not profile.issues:
        print("  - None")
    for issue in profile.issues:
        target = f" [{issue.column}]" if issue.column else ""
        print(f"  - ({issue.severity}) {issue.code}{target}: {issue.message}")


if __name__ == "__main__":
    main()
