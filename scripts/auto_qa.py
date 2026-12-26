"""Run AAE's real streaming API against synthetic datasets; no third-party SDKs."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
TOOLS = {
    "profile", "segment_compare", "group_agg", "text_to_sql", "sql_query",
    "filter", "anomalies", "distribution", "design_chart", "retention", "ab",
    "correlations", "chart", "charts", "planning", "validating", "generating",
    "finish", "clarify", "time_series", "linear_regression", "call_tool",
    "design_dashboard", "design_report", "hypothesis_check", "semantic_context",
    "business_knowledge", "verified_claim", "rejected_claim",
}
ERROR_CODES = (
    "timeout", "budget_exhausted", "invalid_tool_params", "malformed_json",
    "truncated_json", "provider_error", "unsupported number", "unverified_claim",
    "synthesis_error", "research_incomplete", "limit_exceeded", "language_mismatch",
    "malformed evidence reference", "ambiguous source", "sql", "cancelled",
    "unsupported action", "expected params schema", "json decode error",
    "chart spec rejected", "data source", "duplicate call",
    "unsupported_number", "unsupported_claim", "context_mismatch",
    "invalid_statistical_conclusion", "unknown_evidence_reference",
    "malformed_evidence_reference", "empty_response", "deterministic_fallback",
)
# Generated independently of AAE. The flagged south shipment is deliberately large.
LOGISTICS = b"""shipment_id,hub_region,delay_hours,flagged
S1,north,2,0
S2,north,4,0
S3,north,6,0
S4,south,9,0
S5,south,15,0
S6,south,96,1
"""
SALES = b"""order_id,category,revenue
O1,books,10
O2,books,30
O3,tools,70
O4,tools,90
"""


def expected_means(data: bytes, group: str, metric: str, filtered=False):
    """Independent oracle, not produced by the system under test."""
    import csv

    buckets: dict[str, list[float]] = {}
    for row in csv.DictReader(data.decode().splitlines()):
        if filtered and row.get("flagged") == "1":
            continue
        buckets.setdefault(row[group], []).append(float(row[metric]))
    return {key: statistics.fmean(values) for key, values in buckets.items()}


def safe_local_url(url: str, *, api=False) -> bool:
    parsed = urllib.parse.urlparse(url)
    allowed = LOCAL_HOSTS - {"host.docker.internal"} if api else LOCAL_HOSTS
    return (
        parsed.scheme == "http"
        and parsed.hostname in allowed
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment
        and (not api or parsed.path in {"", "/"})
    )


def json_request(url: str, body=None, timeout=10):
    request = urllib.request.Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with OPENER.open(request, timeout=timeout) as response:
        return json.load(response)


def multipart(fields: dict[str, str], filename: str, data: bytes):
    boundary = "aae-qa-" + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.extend([
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                f"\r\n\r\n{value}\r\n"
            ).encode(),
        ])
    chunks.extend([
        (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
         f'filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n').encode(),
        data, f"\r\n--{boundary}--\r\n".encode(),
    ])
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def sse_events(lines):
    """Parse SSE frames, including multi-line data and comment heartbeats."""
    event, data = "message", []
    for raw in lines:
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            if data:
                yield event, json.loads("\n".join(data))
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if data:
        yield event, json.loads("\n".join(data))


@dataclass
class Turn:
    done: dict[str, Any] = field(default_factory=dict)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    reply: str = ""
    diagnostics: list[str] = field(default_factory=list)
    ttft_s: float | None = None
    elapsed_s: float = 0.0


def category(value: Any) -> list[str]:
    raw = str(value).lower()
    return [code for code in ERROR_CODES if code in raw]


def diagnostic_categories(value: Any) -> list[str]:
    """Publish only allowlisted reason codes, never claim or expected text."""
    if not isinstance(value, list):
        return []
    return sorted({
        code
        for item in value if isinstance(item, dict)
        for code in category(item.get("reason"))
    })


def run_turn(
    base, mode, prompt, filename, dataset, conversation, history, timeout,
    *, active_artifacts=None,
):
    turn = Turn()
    fields = {
        "message": prompt, "research_mode": mode, "use_llm": "true",
        "history_json": json.dumps(history), "conversation_id": conversation,
    }
    if active_artifacts:
        fields["active_artifacts_json"] = json.dumps(active_artifacts)
    body, content_type = multipart(fields, filename, dataset)
    request = urllib.request.Request(
        base + "/api/v1/agent/stream", data=body,
        headers={"Content-Type": content_type, "Accept": "text/event-stream"},
    )
    start = time.monotonic()
    try:
        with OPENER.open(request, timeout=timeout) as response:
            def bounded_lines():
                for line in response:
                    if time.monotonic() - start > timeout:
                        raise TimeoutError
                    yield line

            for event, item in sse_events(bounded_lines()):
                if event == "token":
                    if turn.ttft_s is None and item.get("preliminary"):
                        turn.ttft_s = round(time.monotonic() - start, 3)
                    turn.reply += str(item.get("text", ""))
                elif event == "replace":
                    turn.reply = str(item.get("text", ""))
                    turn.diagnostics.extend(category(item.get("fallback_reason")))
                    turn.diagnostics.extend(
                        diagnostic_categories(item.get("diagnostics"))
                    )
                elif event == "evidence":
                    turn.evidence = item.get("items", [])
                elif event == "artifact":
                    turn.artifacts.append(item)
                elif event == "timeline_step":
                    turn.timeline.append(item)
                elif event == "error":
                    turn.diagnostics.extend(category(item))
                elif event == "done":
                    turn.done = item
                    if isinstance(item.get("artifacts"), list):
                        turn.artifacts = item["artifacts"]
                    if isinstance(item.get("timeline"), list):
                        turn.timeline = item["timeline"]
                    break
    except (OSError, ValueError) as exc:
        turn.diagnostics.append(
            "timeout" if isinstance(exc, TimeoutError) else type(exc).__name__
        )
    turn.elapsed_s = round(time.monotonic() - start, 3)
    return turn


def near(value, expected):
    return (
        isinstance(value, (float, int))
        and not isinstance(value, bool)
        and math.isclose(value, expected, abs_tol=0.0001, rel_tol=0)
    )


def is_mean(metric, target, *, generic=False):
    name = str(metric or "").lower()
    return ("mean" in name or "avg" in name or "average" in name) and (
        target in name or generic
    )


def oracle_matches(turn: Turn, expected, target):
    """Check group-bound means, not arbitrary matching numbers in the answer."""
    # SQL aliases alone do not establish a metric. Match the table's pinned
    # SQL source, when available, and only accept aliases indicating a mean.
    mean_sql_steps = {
        version.get("source_step_id")
        for art in turn.artifacts if art.get("kind") == "sql"
        for version in art.get("versions", [])
        if version.get("verified") and version.get("source_step_id")
        and re.search(
            rf"\bavg\s*\(\s*[\"\x60]?{re.escape(target)}[\"\x60]?\s*\)",
            str(version.get("sql", "")), re.IGNORECASE,
        )
    }
    matches = {}
    for group, mean in expected.items():
        supported = any(
            str(ref.get("group")) == group
            and is_mean(ref.get("metric"), target)
            and near(ref.get("value"), mean)
            for ref in turn.evidence
        )
        if not supported:
            for artifact in turn.artifacts:
                if artifact.get("kind") != "table":
                    continue
                for version in artifact.get("versions", []):
                    if version.get("verified") is not True:
                        continue
                    table = version.get("table_data") or {}
                    cols = table.get("columns", [])
                    params = version.get("params") or {}
                    # Generic 'mean' columns need metric provenance.
                    generic = (
                        params.get("metric_column") == target
                        or version.get("source_step_id") in mean_sql_steps
                    )
                    for row in table.get("rows", []):
                        if isinstance(row, dict):
                            row = [row.get(col) for col in cols]
                        if not isinstance(row, (list, tuple)) or group not in row:
                            continue
                        if any(
                            is_mean(col, target, generic=generic)
                            and near(val, mean)
                            for col, val in zip(cols, row, strict=False)
                        ):
                            supported = True
        matches[group] = supported
    return matches


def chart_matches(turn: Turn, expected):
    """Require verified, pinned chart data with the correct group/value pairs."""
    for artifact in turn.artifacts:
        if artifact.get("kind") != "chart":
            continue
        for version in artifact.get("versions", []):
            if not (version.get("verified") and version.get("source_step_id")):
                continue
            pairs = []
            for trace in (version.get("figure") or {}).get("data", []):
                x, y = trace.get("x", []), trace.get("y", [])
                if trace.get("orientation") == "h":
                    x, y = y, x
                pairs.extend(zip(x, y, strict=False))
            if all(
                any(str(x) == group and near(y, val) for x, y in pairs)
                for group, val in expected.items()
            ):
                return True
    return False


def answer_matches(reply: str, expected: dict[str, float]) -> bool:
    """Bind an explicit number to its group; do not credit a bag of numbers."""
    if not expected:
        return False
    groups = sorted(expected, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![\w])(" + "|".join(re.escape(g) for g in groups) + r")(?![\w])",
        re.IGNORECASE,
    )
    mentions = list(pattern.finditer(reply))
    numeric = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?(?!\w|\.\d)")
    matched: dict[str, list[float]] = {group.lower(): [] for group in groups}
    for i, mention in enumerate(mentions):
        end = mentions[i + 1].start() if i + 1 < len(mentions) else len(reply)
        # Do not associate numbers from a later sentence/row with this group.
        segment = reply[mention.end():end].split("\n", 1)[0]
        segment = re.split(r"[.!?](?=\s|$)", segment, maxsplit=1)[0]
        numbers = numeric.findall(segment)
        if numbers:
            matched[mention.group().lower()].append(float(numbers[0].replace(",", ".")))
    return all(
        matched[group.lower()] and all(near(v, mean) for v in matched[group.lower()])
        for group, mean in expected.items()
    )


def summarize(turn, name, mode, expected, target, *, chart=False, sql=False):
    done = turn.done
    matches = oracle_matches(turn, expected, target)
    steps = [
        {
            "action": s.get("action") if s.get("action") in TOOLS else "other",
            "tool": s.get("tool") if s.get("tool") in TOOLS else None,
            "status": s.get("status") if s.get("status") in
            {"ok", "warn", "error", "running"} else "other",
            "duration_ms": s.get("duration_ms")
            if isinstance(s.get("duration_ms"), (int, float)) else None,
            "plan_duration_ms": s.get("plan_duration_ms")
            if isinstance(s.get("plan_duration_ms"), (int, float)) else None,
            "exec_duration_ms": s.get("exec_duration_ms")
            if isinstance(s.get("exec_duration_ms"), (int, float)) else None,
            "errors": category(s.get("summary")) + category(s.get("warnings"))
            if s.get("status") in {"warn", "error"} else [],
        }
        for s in turn.timeline
    ]
    checks = {
        "done": bool(done),
        "llm_research": done.get("plan_mode") == "llm_research",
        "verified_answer": done.get("verified") is True,
        "no_fallback": done.get("used_fallback") is False,
        "ground_truth": all(matches.values()),
        "answer_present": bool(turn.reply.strip()),
        "answer_mentions_results": answer_matches(turn.reply, expected),
    }
    if chart:
        checks["verified_chart"] = chart_matches(turn, expected)
    if sql:
        checks["sql_executed"] = any(
            s["tool"] in {"text_to_sql", "sql_query"} and s["status"] == "ok"
            for s in steps
        )
    errors = sorted(set(
        turn.diagnostics + category(done.get("fallback_reason"))
        + diagnostic_categories(done.get("diagnostics"))
        + category(done.get("artifact_warnings"))
        + [err for s in steps for err in s["errors"]]
    ))
    return {
        "case": name, "mode": mode, "passed": all(checks.values()),
        "checks": checks, "expected_means": expected, "matched_groups": matches,
        "elapsed_s": turn.elapsed_s, "ttft_s": turn.ttft_s,
        "synthesis_mode": (
            done.get("synthesis_mode")
            if done.get("synthesis_mode") in {
                "llm_synthesis", "deterministic_fallback", "deterministic", "clarify"
            }
            else None
        ),
        "fallback_categories": category(done.get("fallback_reason")),
        "evidence_count": len(turn.evidence),
        "artifact_kinds": [
            a["kind"] for a in turn.artifacts
            if a.get("kind") in {"table", "chart", "report", "sql", "dashboard"}
        ],
        "timeline": steps, "error_categories": errors,
    }


def current_versions(turn: Turn, kind: str):
    """Require current-turn artifacts, not client history or a bare Verified flag."""
    fingerprint = turn.done.get("dataset_fingerprint")
    if not isinstance(fingerprint, str) or not fingerprint:
        return
    for art in turn.artifacts:
        if art.get("kind") != kind or art.get("dataset_fingerprint") != fingerprint:
            continue
        for version in art.get("versions", []):
            if (
                version.get("version") == art.get("current_version")
                and version.get("dataset_fingerprint") == fingerprint
                and version.get("execution_id")
                and (not turn.done.get("execution_id")
                     or version["execution_id"] == turn.done["execution_id"])
                and not version.get("client_supplied")
            ):
                yield art, version


def bound_evidence(turn: Turn, execution: str, fingerprint: str):
    """Build an unambiguous current-execution evidence index."""
    index = {}
    repeated = set()
    for ref in turn.evidence:
        eid = ref.get("id")
        if (
            isinstance(eid, str) and ref.get("execution_id") == execution
            and ref.get("dataset_fingerprint") == fingerprint
            and ref.get("source_step_id")
        ):
            if eid in index:
                repeated.add(eid)
            index[eid] = ref
    return {eid: ref for eid, ref in index.items() if eid not in repeated}


def matching_refs(refs, expected, target):
    return all(
        any(ref.get("group") == group and is_mean(ref.get("metric"), target)
            and near(ref.get("value"), mean) for ref in refs)
        for group, mean in expected.items()
    )


def exact_chart_pairs(figure, expected):
    pairs = []
    for trace in figure.get("data", []):
        x, y = trace.get("x", []), trace.get("y", [])
        if trace.get("orientation") == "h":
            x, y = y, x
        pairs.extend((str(group), value) for group, value in zip(x, y, strict=False))
    return (
        {g for g, _ in pairs} == set(expected)
        and all(near(value, expected[group]) for group, value in pairs)
    )


def visuals_match(turn, visual, expected, target, group_column, execution):
    if not isinstance(visual, dict):
        return False
    fp = turn.done.get("dataset_fingerprint")
    if (
        visual.get("dataset_fingerprint") != fp
        or visual.get("execution_id") != execution
    ):
        return False
    refs = bound_evidence(turn, execution, fp)
    chart_ok = table_ok = False
    for tile in visual.get("tiles", []):
        ids = tile.get("evidence_ids", [])
        step = tile.get("source_step_id")
        if (
            not ids or not step or any(
                eid not in refs or refs[eid].get("source_step_id") != step
                for eid in ids
            )
        ):
            return False
        tile_refs = [refs[eid] for eid in ids]
        if tile.get("kind") == "chart":
            spec = tile.get("chart_spec") or {}
            if spec.get("source_step_id") != step:
                return False
            if matching_refs(tile_refs, expected, target):
                chart_ok |= exact_chart_pairs(tile.get("figure") or {}, expected)
        elif tile.get("kind") == "table":
            table = tile.get("table_data") or {}
            cols = table.get("columns", [])
            group_field = next((c for c in (group_column, "group", "segment")
                                if c in cols), None)
            if group_field is None or not matching_refs(tile_refs, expected, target):
                continue
            possible = [
                idx for idx, col in enumerate(cols)
                if is_mean(col, target, generic=True) or (
                    col == "value" and tile.get("data_ref") == "group_agg"
                )
            ]
            grp = cols.index(group_field)
            for idx in possible:
                pairs = [
                    (str(row[grp]), row[idx]) for row in table.get("rows", [])
                    if isinstance(row, list) and len(row) == len(cols)
                ]
                table_ok |= (
                    {g for g, _ in pairs} == set(expected)
                    and all(near(value, expected[group]) for group, value in pairs)
                )
    return chart_ok and table_ok


def dashboard_matches(turn, expected, target, group_column):
    return any(
        version.get("verified") is True and visuals_match(
            turn, version.get("dashboard"), expected, target, group_column,
            version["execution_id"],
        )
        for _, version in current_versions(turn, "dashboard")
    )


def report_matches(turn, expected, target, group_column, *, previous=None):
    for art, version in current_versions(turn, "report"):
        report = version.get("report") or {}
        fp = turn.done.get("dataset_fingerprint")
        execution = version["execution_id"]
        if (
            version.get("verified") is not False
            or report.get("dataset_fingerprint") != fp
            or report.get("execution_id") != execution
        ):
            continue
        if previous and (
            art.get("id") != previous.get("id")
            or version["version"] != previous.get("current_version", 0) + 1
            or execution == previous.get("versions", [{}])[-1].get("execution_id")
        ):
            continue
        refs = bound_evidence(turn, execution, fp)
        selected = []
        valid = True
        for section in report.get("sections", []):
            for row in section.get("evidence", []):
                ref = refs.get(row.get("id"))
                if not ref or any(row.get(k) != ref.get(k) for k in (
                    "label", "display", "source_step_id", "metric",
                    "group", "conditions"
                )):
                    valid = False
                    break
                selected.append(ref)
        if (
            valid and matching_refs(selected, expected, target)
            and visuals_match(turn, report.get("visuals"), expected, target,
                              group_column, execution)
        ):
            return True
    return False


def hypothesis_matches(turn, expected, target, *, left="south", right="north"):
    """Verify the declared comparison, its outcome, and exact evidence binding."""
    for step in turn.timeline:
        if step.get("action") != "hypothesis_check":
            continue
        outcome = step.get("result_preview") or {}
        criterion = outcome.get("criterion") or {}
        if (
            outcome.get("status") != "criterion_met"
            or outcome.get("interpretation") != "exploratory_descriptive_comparison"
            or criterion.get("left_group") != left
            or criterion.get("right_group") != right
            or criterion.get("operator") != "gt"
            or not is_mean(criterion.get("metric"), target)
            or expected[left] <= expected[right]
        ):
            continue
        ids = outcome.get("evidence_ids", [])
        step_id = outcome.get("source_step_id")
        fp = turn.done.get("dataset_fingerprint")
        selected = [ref for ref in turn.evidence if ref.get("id") in ids
                    and ref.get("source_step_id") == step_id
                    and ref.get("dataset_fingerprint") == fp]
        executions = {ref.get("execution_id") for ref in selected}
        if (
            len(ids) == len(selected) == 2 and len(executions) == 1
            and None not in executions and matching_refs(selected, expected, target)
        ):
            return True
    return False


def write_report(out: Path, report):
    out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8"
    )
    lines = [
        "## AAE live synthetic QA", "",
        f"Commit: `{report['commit']}`",
        f"Status: **{report['status']}**",
        f"Suite: {report.get('suite', 'basic')} · "
        f"model: {report.get('model', 'unknown')}", "",
        "| Case | Mode | Result | Seconds | Failed checks |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for case in report["cases"]:
        failed = ", ".join(k for k, v in case["checks"].items() if not v)
        status = "PASS" if case["passed"] else "FAIL"
        lines.append(
            f"| {case['case']} | {case['mode']} | {status} | "
            f"{case['elapsed_s']} | {failed or '-'} |"
        )
    cases = report["cases"]
    if cases:
        for label, key in (
            ("Numerical ground truth", "ground_truth"),
            ("Verified answer", "verified_answer"),
            ("LLM research completed", "llm_research"),
            ("Verified chart", "verified_chart"),
            ("SQL executed", "sql_executed"),
            ("Verified hypothesis criterion", "hypothesis_criterion"),
            ("Evidence-bound dashboard", "dashboard"),
            ("Structured report", "structured_report"),
        ):
            applicable = [c for c in cases if key in c["checks"]]
            if applicable:
                count = sum(c["checks"][key] for c in applicable)
                lines.append(f"\n- {label}: {count}/{len(applicable)}")
        lines.append("")
    if report.get("blocked"):
        lines.extend(["", "Blocked: " + report["blocked"]])
    lines.extend([
        "", "<details><summary>Structured diagnostics (synthetic only)</summary>",
        "", "```json", json.dumps(report, indent=2, ensure_ascii=True),
        "```", "</details>", "",
    ])
    (out / "latest.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=Path(".aae-qa"))
    parser.add_argument("--commit", default="unknown")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--quick", action="store_true", help="Only the Fast case")
    mode_group.add_argument("--extended", action="store_true",
                            help="Include hypothesis, dashboard and report refinement")
    args = parser.parse_args()
    commit = args.commit if re.fullmatch(r"[0-9a-f]{7,40}", args.commit) else "unknown"
    report = {
        "commit": commit, "status": "BLOCKED", "cases": [], "suite_version": 2,
        "suite": "quick" if args.quick else "extended" if args.extended else "basic",
    }
    base = args.base.rstrip("/")
    exit_code = 2
    try:
        if not safe_local_url(base, api=True):
            report["blocked"] = "API must be a local HTTP origin"
            return exit_code
        settings = json_request(base + "/api/v1/llm/settings")
        pid = settings.get("active_provider")
        endpoint = settings.get("endpoints", {}).get(pid, "")
        if pid not in {"ollama", "lm_studio"} or not safe_local_url(endpoint):
            report["blocked"] = "Select a local Ollama or LM Studio provider"
            return exit_code
        connection = json_request(base + "/api/v1/llm/test", {})
        if connection.get("ok") is not True:
            report["blocked"] = "Local model connection test failed"
            return exit_code
        model = settings.get("active_model", "")
        report["provider"] = pid
        report["model"] = (model if isinstance(model, str)
                           and re.fullmatch(r"[a-zA-Z0-9._:/+-]{1,120}", model)
                           else "unknown")
        report["budgets_s"] = {
            key: settings.get(key)
            for key in ("fast_budget_s", "deep_budget_s", "timeout_s")
            if isinstance(settings.get(key), (int, float))
        }
        fast = float(settings.get("fast_budget_s", 90)) + 30
        deep = float(settings.get("deep_budget_s", 120)) + 30
        sales_q = "Compare mean revenue for each category. Give actual numbers."
        deep_q = (
            "Compare mean delay_hours by hub_region. Give the actual means "
            "and create an interactive bar chart of them."
        )
        follow_q = (
            "Now exclude flagged shipments (flagged = 1) from that comparison "
            "using read-only SQL. Recalculate the means for each region."
        )
        plans = [
            ("sales_comparison", "fast", sales_q, "sales_qa.csv", SALES,
             "category", "revenue", fast, False, False),
            ("logistics_chart", "deep", deep_q, "logistics_qa.csv", LOGISTICS,
             "hub_region", "delay_hours", deep, True, False),
            ("filtered_followup", "deep", follow_q, "logistics_qa.csv", LOGISTICS,
             "hub_region", "delay_hours", deep, False, True),
        ]
        if args.extended:
            plans.extend([
                ("hypothesis_dashboard", "deep",
                 "Test the descriptive hypothesis that south mean delay_hours exceeds "
                 "north mean delay_hours. Use a declared comparison criterion, give "
                 "actual means and create a dashboard with a bar chart "
                 "and result table.",
                 "logistics_qa.csv", LOGISTICS, "hub_region", "delay_hours",
                 deep, False, False),
                ("analytical_report", "deep",
                 "Create an analytical report comparing mean delay_hours "
                 "by hub_region. "
                 "Include both actual means as findings, a bar chart and result table.",
                 "logistics_qa.csv", LOGISTICS, "hub_region", "delay_hours",
                 deep, False, False),
                ("report_refinement", "deep",
                 "Refine the previous analytical report using read-only SQL, excluding "
                 "flagged = 1. Recalculate both means and update the bar chart "
                 "and table.",
                 "logistics_qa.csv", LOGISTICS, "hub_region", "delay_hours",
                 deep, False, True),
            ])
        history = []
        previous_report = None
        for name, mode, question, file, data, group, metric, limit, chart, sql in (
            plans[:1] if args.quick else plans
        ):
            current = json_request(base + "/api/v1/llm/settings")
            if (current.get("active_provider") != pid
                or current.get("active_model") != model
                or current.get("endpoints", {}).get(pid) != endpoint):
                report["blocked"] = "Provider configuration changed during QA"
                return exit_code
            if name not in {"filtered_followup", "report_refinement"}:
                history = []
                conversation = uuid.uuid4().hex
            print(f"[{mode}] {name} ...", flush=True)
            if name == "report_refinement" and previous_report:
                question += f" Update report ID {previous_report['id']}."
            turn = run_turn(
                base, mode, question, file, data, conversation, history, limit,
                active_artifacts=[previous_report] if name == "report_refinement"
                and previous_report else None,
            )
            expected = expected_means(data, group, metric, filtered=sql)
            result = summarize(
                turn, name, mode, expected, metric, chart=chart, sql=sql,
            )
            if name == "hypothesis_dashboard":
                result["checks"]["hypothesis_criterion"] = hypothesis_matches(
                    turn, expected, metric
                )
                result["checks"]["dashboard"] = dashboard_matches(
                    turn, expected, metric, group
                )
            elif name in {"analytical_report", "report_refinement"}:
                result["checks"]["structured_report"] = report_matches(
                    turn, expected, metric, group,
                    previous=previous_report if name == "report_refinement" else None,
                )
                if name == "analytical_report":
                    previous_report = next((art for art, version in
                                           current_versions(turn, "report")
                                           if version.get("report")), None)
                else:
                    result["checks"]["previous_report_available"] = bool(
                        previous_report
                    )
            result["checks"]["selected_model"] = (
                turn.done.get("provider") == pid and turn.done.get("model") == model
            )
            result["passed"] = all(result["checks"].values())
            report["cases"].append(result)
            history.extend([
                {"role": "user", "content": question},
                {"role": "assistant", "content": turn.reply},
            ])
            print(
                f"  {'PASS' if result['passed'] else 'FAIL'} "
                f"({turn.elapsed_s}s)", flush=True,
            )
            write_report(args.out, report)
        passed = all(case["passed"] for case in report["cases"])
        report["status"] = "PASS" if passed else "FAIL"
        exit_code = 0 if passed else 1
    except (OSError, ValueError, TypeError) as exc:
        report["blocked"] = type(exc).__name__
    finally:
        write_report(args.out, report)
        print(f"Report: {args.out / 'latest.md'}", flush=True)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
