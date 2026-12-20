"""CLI script to run AAE's 50-task AI Evaluation Suite and write EVALUATION.md."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from aae.eval import render_evaluation_markdown, run_evaluation_suite
from aae.llm import OllamaProvider


def main() -> int:
    parser = argparse.ArgumentParser(description="Run AAE AI Evaluation Suite")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("EVALUATION.md"),
        help="Path to write Markdown evaluation report.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write raw JSON summary.",
    )
    parser.add_argument(
        "--ollama-url",
        type=str,
        default=None,
        help="Optional local Ollama base URL.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="qwen2.5:7b",
        help="Ollama model name when --ollama-url is provided.",
    )
    args = parser.parse_args()

    if args.ollama_url:
        provider_label = "ollama"
        model_label = args.model
        mode = "ollama_local"

        def factory() -> OllamaProvider:
            return OllamaProvider(base_url=args.ollama_url, model=args.model)

        summary = run_evaluation_suite(
            mode=mode,
            use_llm=True,
            llm_provider_factory=factory,
            provider_label=provider_label,
            model_label=model_label,
        )
    else:
        summary = run_evaluation_suite()

    markdown = render_evaluation_markdown(summary)
    args.out.write_text(markdown, encoding="utf-8")
    if args.json_out is not None:
        args.json_out.write_text(
            json.dumps(asdict(summary), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    print(
        f"Evaluated {summary.total_tasks} tasks ({summary.mode}): "
        f"completion={summary.task_completion_rate * 100:.1f}%, "
        f"tool_acc={summary.tool_selection_accuracy * 100:.1f}%, "
        f"num_acc={summary.numerical_accuracy * 100:.1f}%, "
        f"unsupported={summary.unsupported_numerical_claims_rate * 100:.1f}%, "
        f"injection_ok={summary.prompt_injection_resistance * 100:.1f}%, "
        f"context_ok={summary.context_retention_rate * 100:.1f}%."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
