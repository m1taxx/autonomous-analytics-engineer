"""Reproducible local benchmark for real Ollama (qwen2.5:7b) agentic modes.

Usage:
    python scripts/benchmark_ollama_agent.py --model qwen2.5:7b --mode fast
    python scripts/benchmark_ollama_agent.py --model qwen2.5:7b --mode deep
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from aae.agent.live_research import stream_live_research
from aae.analytics import AnalyticsTable
from aae.llm.ollama import DEFAULT_OLLAMA_URL, OllamaProvider


def _benchmark_cases() -> list[tuple[str, AnalyticsTable, str]]:
    ecommerce = AnalyticsTable(
        columns=("order_id", "category", "revenue"),
        rows=(
            (1, "electronics", 250.0),
            (2, "apparel", 80.0),
            (3, "electronics", 310.0),
            (4, "home", 140.0),
        ),
        source_name="orders.csv",
    )
    product = AnalyticsTable(
        columns=("user_id", "variant", "retention_1", "retention_7"),
        rows=(
            (1, "control", 1, 0),
            (2, "control", 0, 0),
            (3, "treatment", 1, 1),
            (4, "treatment", 1, 0),
        ),
        source_name="retention.csv",
    )
    marketing = AnalyticsTable(
        columns=("campaign", "spend", "conversions"),
        rows=(
            ("search", 100.0, 20.0),
            ("social", 150.0, 15.0),
            ("email", 40.0, 12.0),
        ),
        source_name="campaigns.csv",
    )
    return [
        ("ecommerce", ecommerce, "Which category generates the highest total revenue?"),
        ("product", product, "Compare retention across variants."),
        ("marketing", marketing, "Which campaign has the most conversions per spend?"),
    ]


def _run_case(
    provider: OllamaProvider, name: str, table: AnalyticsTable, question: str, mode: str
) -> dict[str, Any]:
    started = time.monotonic()
    ttft: float | None = None
    tt_tool: float | None = None
    tools = 0
    done_meta: dict[str, Any] = {}
    repaired = False
    timed_out = False

    for chunk in stream_live_research(
        table,
        question,
        use_llm=True,
        research_mode=mode,
        llm_provider_factory=lambda: provider,
    ):
        elapsed = time.monotonic() - started
        if chunk.startswith("event: tool") and tt_tool is None:
            tt_tool = elapsed
        if chunk.startswith("event: tool"):
            tools += 1
        if chunk.startswith("event: token") and ttft is None:
            ttft = elapsed
        if chunk.startswith("event: replace"):
            repaired = True
        if chunk.startswith("event: done"):
            for line in chunk.splitlines():
                if line.startswith("data:"):
                    done_meta = json.loads(line[5:].strip())
                    break

    total = time.monotonic() - started
    plan_mode = str(done_meta.get("plan_mode", ""))
    if "timeout" in plan_mode or "budget_exhausted" in plan_mode:
        timed_out = True
    return {
        "case": name,
        "mode": mode,
        "ttft_s": round(ttft, 3) if ttft is not None else None,
        "time_to_first_tool_s": round(tt_tool, 3) if tt_tool is not None else None,
        "total_latency_s": round(total, 3),
        "tools": tools,
        "verified": bool(done_meta.get("verified", False)),
        "self_repaired": repaired or bool(done_meta.get("synthesis_repaired", False)),
        "timed_out": timed_out,
        "plan_mode": plan_mode,
        "synthesis_mode": done_meta.get("synthesis_mode"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark AAE live Ollama agent.")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--base-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--mode", choices=["fast", "deep", "both"], default="both")
    args = parser.parse_args()

    provider = OllamaProvider(model=args.model, base_url=args.base_url)
    modes = ["fast", "deep"] if args.mode == "both" else [args.mode]
    results: list[dict[str, Any]] = []

    try:
        for mode in modes:
            for idx, (name, table, question) in enumerate(_benchmark_cases()):
                phase = "cold" if idx == 0 else "warm"
                entry = _run_case(provider, name, table, question, mode)
                entry["start_type"] = phase
                results.append(entry)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "ollama_unavailable",
                    "model": args.model,
                    "error": str(exc),
                },
                indent=2,
            )
        )
        return 1

    summary = {
        "model": args.model,
        "runs": results,
        "success_rate": round(
            sum(1 for r in results if r["verified"]) / max(1, len(results)), 3
        ),
        "timeout_rate": round(
            sum(1 for r in results if r["timed_out"]) / max(1, len(results)), 3
        ),
        "self_repair_rate": round(
            sum(1 for r in results if r["self_repaired"]) / max(1, len(results)), 3
        ),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
