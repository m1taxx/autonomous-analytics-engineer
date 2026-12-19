import { LineChart } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { PlotlyChart } from "../components/PlotlyChart";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import type { RetentionResponse } from "../types/api";
import { formatPct, retentionToMarkdown } from "../utils/export";

interface RetentionViewProps {
  file: File | null;
  dark: boolean;
  flagCols: string;
  cohortCol: string;
  onFlagColsChange: (v: string) => void;
  onCohortColChange: (v: string) => void;
  loading: boolean;
  error: string | null;
  report: RetentionResponse | null;
  onRun: () => void;
}

export function RetentionView({
  file,
  dark,
  flagCols,
  cohortCol,
  onFlagColsChange,
  onCohortColChange,
  loading,
  error,
  report,
  onRun,
}: RetentionViewProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Retention Analysis</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            Overall and per-cohort retention computed deterministically from flag columns
          </p>
        </div>
        <div className="flex items-center gap-2">
          {report ? (
            <ExportButtons
              baseName="aae-retention"
              data={report}
              markdown={retentionToMarkdown(report)}
            />
          ) : null}
          <button
            type="button"
            disabled={!file || loading || !flagCols.trim()}
            onClick={onRun}
            className="inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <LineChart className="h-4 w-4" />
            Compute Retention
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
          Flag columns (LABEL=col,…)
          <input
            type="text"
            value={flagCols}
            placeholder="D1=retention_1,D7=retention_7"
            onChange={(e) => onFlagColsChange(e.target.value)}
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
          Cohort column (optional)
          <input
            type="text"
            value={cohortCol}
            placeholder="version"
            onChange={(e) => onCohortColChange(e.target.value)}
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
          />
        </label>
      </div>

      {loading ? <LoadingBanner label="Computing retention cohorts..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {report ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Total Users" value={report.total_users.toLocaleString()} />
            <KpiCard label="Cohorts" value={report.cohorts.length} />
            {report.overall_windows.slice(0, 2).map((w) => (
              <KpiCard
                key={w.label}
                label={`Overall ${w.label}`}
                value={formatPct(w.rate)}
                hint={`${w.retained_count} / ${w.cohort_size}`}
              />
            ))}
          </div>

          <PlotlyChart figure={report.charts?.retention} dark={dark} />

          <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                <tr>
                  <th className="px-4 py-2.5">Window</th>
                  <th className="px-4 py-2.5 text-right">Cohort Size</th>
                  <th className="px-4 py-2.5 text-right">Retained</th>
                  <th className="px-4 py-2.5 text-right">Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--aae-border)]">
                {report.overall_windows.map((w) => (
                  <tr key={w.label}>
                    <td className="px-4 py-2 font-mono text-xs font-medium">{w.label}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{w.cohort_size}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{w.retained_count}</td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {formatPct(w.rate)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  );
}
