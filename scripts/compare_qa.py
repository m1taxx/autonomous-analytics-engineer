"""Compare completed synthetic QA reports locally, without contacting providers."""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path


def signature(report):
    if report.get("status") not in {"PASS", "FAIL"} or report.get("suite_version") != 2:
        raise ValueError("Expected a completed version-2 QA report.")
    cases = report.get("cases", [])
    expected_count = {"quick": 1, "basic": 3, "extended": 6}
    if len(cases) != expected_count.get(report.get("suite")):
        raise ValueError("Incomplete QA suite.")
    names = [case["case"] for case in cases]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate case names.")
    return (
        report["suite"], report.get("budgets_s"),
        [(c["case"], c["mode"], c["expected_means"], sorted(c["checks"]))
         for c in cases],
    )


def compare_reports(reports):
    if len(reports) < 2:
        raise ValueError("At least two reports are required.")
    reference = signature(reports[0])
    output = []
    for report in reports:
        if signature(report) != reference:
            raise ValueError("Different suites, budgets, cases, or oracles.")
        cases = report["cases"]
        checks = {}
        for case in cases:
            for key, passed in case["checks"].items():
                if type(passed) is not bool:
                    raise ValueError("Invalid check value.")
                count = checks.setdefault(key, {"passed": 0, "total": 0})
                count["passed"] += int(passed)
                count["total"] += 1
        ttft = [c["ttft_s"] for c in cases if c.get("ttft_s") is not None]
        output.append({
            "provider": report.get("provider"),
            "model": report.get("model"),
            "commit": report.get("commit"),
            "cases_passed": sum(all(c["checks"].values()) for c in cases),
            "cases_total": len(cases),
            "median_elapsed_s": statistics.median(c["elapsed_s"] for c in cases),
            "median_ttft_s": statistics.median(ttft) if ttft else None,
            "ttft_observations": len(ttft),
            "checks": checks,
            "cases": {c["case"]: all(c["checks"].values()) for c in cases},
        })
    return {"suite": reference[0], "budgets_s": reference[1], "models": output}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        reports = [json.loads(p.read_text(encoding="utf-8")) for p in args.reports]
        result = json.dumps(compare_reports(reports), indent=2)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    if args.out:
        args.out.write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
