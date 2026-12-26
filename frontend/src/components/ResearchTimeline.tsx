import { useState } from "react";
import type { ResearchTimelineStep } from "../types/api";

interface ResearchTimelineProps {
  steps: ResearchTimelineStep[];
  defaultOpen?: boolean;
}

function effectiveStatus(step: ResearchTimelineStep): string {
  const lowerSummary = (step.summary || "").toLowerCase();
  if (
    step.action === "budget_exhausted" ||
    (step.status === "ok" && lowerSummary.includes("budget_exhausted"))
  ) {
    return "warn";
  }
  return step.status;
}

function statusLabel(status: string): string {
  if (status === "reused") return "reused result";
  if (status === "verified_claim") return "verified claim";
  if (status === "incomplete_research" || status === "incomplete") return "incomplete research";
  if (status === "rejected_claim") return "rejected claim";
  return status;
}

function statusTone(status: string): string {
  if (status === "error" || status === "rejected_claim") {
    return "text-rose-600 dark:text-rose-300 bg-rose-500/10 border-rose-500/25";
  }
  if (status === "warn" || status === "incomplete_research" || status === "incomplete") {
    return "text-amber-700 dark:text-amber-300 bg-amber-500/10 border-amber-500/25";
  }
  if (status === "running") {
    return "text-sky-700 dark:text-sky-300 bg-sky-500/10 border-sky-500/25 animate-pulse";
  }
  if (status === "reused") {
    return "text-indigo-700 dark:text-indigo-300 bg-indigo-500/10 border-indigo-500/25";
  }
  if (status === "verified_claim") {
    return "text-emerald-700 dark:text-emerald-300 bg-emerald-500/10 border-emerald-500/25";
  }
  return "text-[var(--aae-accent-strong)] bg-[var(--aae-accent-soft)] border-[var(--aae-border)]";
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function JoinDetails({ result }: { result: unknown }) {
  if (!Array.isArray(result) || !result.length) return null;
  return (
    <div className="space-y-2">
      <p>Candidate joins use nonempty text keys. SQL casts or filters can change the counts.</p>
      {result.slice(0, 12).map((raw, index) => {
        const hint = asRecord(raw);
        if (!hint) return null;
        const full = hint.scan === "full_nonempty_text_keys";
        const count = (value: unknown) =>
          typeof value === "number" && Number.isFinite(value) ? value.toLocaleString() : "—";
        return (
          <div key={index} className="break-words rounded border border-[var(--aae-border)] p-2">
            <p className="font-mono">
              {String(hint.left_table)}.{String(hint.left_column)}
              {" ↔ "}{String(hint.right_table)}.{String(hint.right_column)}
            </p>
            {full ? (
              <div className="mt-1 tabular-nums">
                <p>{String(hint.cardinality).replaceAll("_", " ")} · Inner join rows {count(hint.inner_join_rows)}</p>
                <p>Unmatched rows · Left {count(hint.left_unmatched_rows)} · Right {count(hint.right_unmatched_rows)}</p>
                <p>Missing keys · Left {count(hint.left_missing_keys)} · Right {count(hint.right_missing_keys)}</p>
              </div>
            ) : <p>Sample only · Cardinality unknown</p>}
          </div>
        );
      })}
    </div>
  );
}

function HypothesisCheckDetails({ result }: { result: unknown }) {
  const outcome = asRecord(result);
  const criterion = asRecord(outcome?.criterion);
  if (!outcome || !criterion) return null;

  const symbols: Record<string, string> = {
    gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=", ne: "≠",
  };
  const left = typeof criterion.left_group === "string" ? criterion.left_group : "Overall";
  const right = typeof criterion.right_group === "string" ? criterion.right_group : "Threshold";
  const leftValue = typeof outcome.left_value === "number" ? String(outcome.left_value) : "—";
  const rightValue = typeof outcome.right_value === "number"
    ? String(outcome.right_value)
    : typeof criterion.threshold === "number" ? String(criterion.threshold) : "—";
  const comparison = symbols[String(criterion.operator)] || "?";
  const outcomeLabel = outcome.status === "criterion_met"
    ? "Criterion met"
    : outcome.status === "criterion_not_met" ? "Criterion not met" : "Inconclusive";
  const evidence = Array.isArray(outcome.evidence_ids)
    ? outcome.evidence_ids.filter((id): id is string => typeof id === "string")
    : [];

  return (
    <div className="space-y-2 rounded-lg border border-[var(--aae-border)] p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold">{String(criterion.metric || "Metric")}</span>
        <span className="font-medium">{outcomeLabel}</span>
      </div>
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2">
        <div className="min-w-0">
          <p className="break-words text-[var(--aae-text-muted)]">{left}</p>
          <p className="break-all text-base font-semibold tabular-nums">{leftValue}</p>
        </div>
        <span className="text-base text-[var(--aae-text-muted)]">{comparison}</span>
        <div className="min-w-0 text-right">
          <p className="break-words text-[var(--aae-text-muted)]">{right}</p>
          <p className="break-all text-base font-semibold tabular-nums">{rightValue}</p>
        </div>
      </div>
      {typeof outcome.unit === "string" && (
        <p className="text-[var(--aae-text-muted)]">Raw evidence unit: {outcome.unit}</p>
      )}
      {evidence.length > 0 && (
        <details>
          <summary className="cursor-pointer">Evidence references ({evidence.length})</summary>
          <ul className="mt-1 break-all font-mono text-[11px]">
            {evidence.map((id) => <li key={id}>{id}</li>)}
          </ul>
        </details>
      )}
      <p className="text-[var(--aae-text-muted)]">
        Descriptive criterion only; not a significance or causality test.
      </p>
    </div>
  );
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function ResearchTimeline({ steps, defaultOpen = false }: ResearchTimelineProps) {
  const [open, setOpen] = useState(defaultOpen);
  const [expandedStepId, setExpandedStepId] = useState<string | null>(null);

  if (!steps || steps.length === 0) return null;

  const totalMs = steps.reduce((acc, s) => acc + (Number.isFinite(s.duration_ms) ? s.duration_ms : 0), 0);

  return (
    <div className="mt-3 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]/80">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left text-xs font-medium text-[var(--aae-text)] transition hover:bg-[var(--aae-accent-soft)]/50"
      >
        <span className="flex items-center gap-2">
          <span className="inline-block h-2 w-2 rounded-full bg-[var(--aae-accent)]" />
          Research Timeline
          <span className="rounded-full bg-[var(--aae-accent-soft)] px-2 py-0.5 text-[11px] text-[var(--aae-accent-strong)]">
            {steps.length} {steps.length === 1 ? "step" : "steps"}
          </span>
        </span>
        <span className="flex items-center gap-2 text-[var(--aae-text-muted)]">
          <span>{formatDuration(totalMs)}</span>
          <span aria-hidden="true">{open ? "▴" : "▾"}</span>
        </span>
      </button>

      {open && (
        <ol className="divide-y divide-[var(--aae-border)]/70 border-t border-[var(--aae-border)]/70 px-3.5 py-1.5">
          {steps.map((step) => {
            const isExpanded = expandedStepId === step.step_id;
            const label = step.action === "hypothesis_check"
              ? "Hypothesis check" : step.action === "join_context"
                ? "Join diagnostics" : step.tool || step.action;
            const displayStatus = effectiveStatus(step);
            return (
              <li key={step.step_id} className="py-2">
                <button
                  type="button"
                  onClick={() => setExpandedStepId(isExpanded ? null : step.step_id)}
                  aria-expanded={isExpanded}
                  className="flex w-full items-start justify-between gap-2 text-left"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-semibold text-[var(--aae-text-muted)]">
                        #{step.index}
                      </span>
                      <span className="text-xs font-semibold text-[var(--aae-text)]">{label}</span>
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase ${statusTone(displayStatus)}`}
                      >
                        {statusLabel(displayStatus)}
                      </span>
                      {step.reused && displayStatus !== "reused" && (
                        <span className="rounded border border-indigo-500/25 bg-indigo-500/10 px-1.5 py-0.5 text-[10px] text-indigo-700 dark:text-indigo-300">
                          reused
                        </span>
                      )}
                      {step.verified === false && (
                        <span className="rounded border border-[var(--aae-border)] px-1.5 py-0.5 text-[10px] text-[var(--aae-text-muted)]">
                          unverified step
                        </span>
                      )}
                    </div>
                    {step.goal && (
                      <p className="mt-1 truncate text-xs text-[var(--aae-text-muted)]">
                        {step.goal}
                      </p>
                    )}
                    {(!step.goal || step.status === "error" || step.status === "warn") && step.summary && (
                      <p className={`mt-1 text-xs text-[var(--aae-text-muted)] ${step.status === "error" || step.status === "warn" ? "whitespace-normal break-words" : "truncate"}`}>
                        {step.summary}
                      </p>
                    )}
                  </div>
                  <span className="shrink-0 text-[11px] tabular-nums text-[var(--aae-text-muted)]">
                    {formatDuration(step.duration_ms)}
                  </span>
                </button>

                {isExpanded && (
                  <div className="mt-2 space-y-1.5 rounded-lg bg-[var(--aae-bg)]/70 p-2.5 text-xs text-[var(--aae-text)]">
                    {step.summary && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Summary: </span>
                        {step.summary}
                      </p>
                    )}
                    {step.source_step_id && step.reused && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Reused from: </span>
                        <span className="font-mono text-[11px]">{step.source_step_id}</span>
                      </p>
                    )}
                    {step.hypothesis && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Hypothesis: </span>
                        {step.hypothesis}
                      </p>
                    )}
                    {step.action === "join_context" && (
                      <JoinDetails result={step.result_preview} />
                    )}
                    {step.action === "hypothesis_check" && (
                      <HypothesisCheckDetails result={step.result_preview} />
                    )}
                    {step.rationale && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Rationale: </span>
                        {step.rationale}
                      </p>
                    )}
                    {step.evidence_check && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Evidence check: </span>
                        {step.evidence_check}
                      </p>
                    )}
                    {step.plan_revision && (
                      <p>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Plan revision: </span>
                        {step.plan_revision}
                      </p>
                    )}
                    {step.completed_parts && step.completed_parts.length > 0 && (
                      <div>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Completed: </span>
                        <ul className="list-disc space-y-0.5 pl-4">
                          {step.completed_parts.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {step.remaining_parts && step.remaining_parts.length > 0 && (
                      <div>
                        <span className="font-semibold text-amber-700 dark:text-amber-300">Remaining: </span>
                        <ul className="list-disc space-y-0.5 pl-4 text-amber-700 dark:text-amber-300">
                          {step.remaining_parts.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {step.limitations && step.limitations.length > 0 && (
                      <div>
                        <span className="font-semibold text-[var(--aae-text-muted)]">Limitations: </span>
                        <ul className="list-disc space-y-0.5 pl-4">
                          {step.limitations.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {(step.plan_duration_ms != null || step.exec_duration_ms != null) && (
                      <p className="text-[11px] tabular-nums text-[var(--aae-text-muted)]">
                        {step.plan_duration_ms != null && (
                          <span>Plan: {formatDuration(step.plan_duration_ms)}</span>
                        )}
                        {step.plan_duration_ms != null && step.exec_duration_ms != null && " · "}
                        {step.exec_duration_ms != null && (
                          <span>Exec: {formatDuration(step.exec_duration_ms)}</span>
                        )}
                      </p>
                    )}
                    {step.sql && (
                      <pre className="overflow-x-auto rounded border border-[var(--aae-border)] bg-[var(--aae-surface)] p-2 font-mono text-[11px]">
                        {step.sql}
                      </pre>
                    )}
                    {step.warnings && step.warnings.length > 0 && (
                      <ul className="list-disc space-y-0.5 pl-4 text-amber-700 dark:text-amber-300">
                        {step.warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
