import { Sparkles } from "lucide-react";
import type { SummaryResult } from "../types/api";

interface SummaryPanelProps {
  summary?: SummaryResult;
}

export function SummaryPanel({ summary }: SummaryPanelProps) {
  if (!summary) return null;

  return (
    <div className="rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="h-4 w-4 text-[var(--aae-accent)]" />
          <span>AI Insights</span>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-full border border-[var(--aae-border)] bg-[var(--aae-bg)] px-2.5 py-0.5 font-mono text-[var(--aae-text-muted)]">
            {summary.usage.provider} / {summary.usage.model}
          </span>
          {summary.used_fallback ? (
            <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 font-medium text-amber-700 dark:text-amber-300">
              Deterministic fallback
            </span>
          ) : (
            <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-medium text-emerald-700 dark:text-emerald-300">
              LLM generated
            </span>
          )}
        </div>
      </div>

      <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-[var(--aae-text)]">
        {summary.text}
      </p>

      {summary.used_fallback && summary.fallback_reason ? (
        <p className="mt-2 text-xs text-[var(--aae-text-muted)]">
          Fallback reason: {summary.fallback_reason}
        </p>
      ) : null}
    </div>
  );
}
