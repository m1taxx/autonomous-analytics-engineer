import { Play, Sparkles } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { PlotlyChart } from "../components/PlotlyChart";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import { SummaryPanel } from "../components/SummaryPanel";
import type { ProfileResponse } from "../types/api";
import { formatNum, formatPct, profileToMarkdown } from "../utils/export";

interface ProfileViewProps {
  file: File | null;
  dark: boolean;
  summarize: boolean;
  onSummarizeChange: (value: boolean) => void;
  loading: boolean;
  error: string | null;
  report: ProfileResponse | null;
  onRun: () => void;
}

export function ProfileView({
  file,
  dark,
  summarize,
  onSummarizeChange,
  loading,
  error,
  report,
  onRun,
}: ProfileViewProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="aae-page-title">Dataset Profile</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            Deterministic column statistics, missingness, duplicates, and quality checks
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="aae-glass inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-surface)] px-3 py-2 text-xs font-medium">
            <input
              type="checkbox"
              checked={summarize}
              onChange={(e) => onSummarizeChange(e.target.checked)}
              className="accent-[var(--aae-accent)]"
            />
            <Sparkles className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
            AI Insights
          </label>
          {report ? (
            <ExportButtons
              baseName="aae-profile"
              data={report}
              markdown={profileToMarkdown(report)}
            />
          ) : null}
          <button
            type="button"
            disabled={!file || loading}
            onClick={onRun}
            className="aae-glass-action inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <Play className="h-4 w-4" />
            Run Profile
          </button>
        </div>
      </div>

      {loading ? <LoadingBanner label="Profiling dataset on FastAPI..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {!report && !loading && !error ? (
        <div className="rounded-xl border border-dashed border-[var(--aae-border)] bg-[var(--aae-surface)] p-8 text-center text-sm text-[var(--aae-text-muted)]">
          Upload a CSV or Excel file above and click <strong>Run Profile</strong>.
        </div>
      ) : null}

      {report ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Rows" value={report.info.rows.toLocaleString()} />
            <KpiCard label="Columns" value={report.info.columns} />
            <KpiCard
              label="Duplicate Rows"
              value={report.duplicate_rows}
              tone={report.duplicate_rows > 0 ? "warn" : "good"}
            />
            <KpiCard
              label="Quality Issues"
              value={report.issues.length}
              tone={report.issues.length > 0 ? "warn" : "good"}
            />
          </div>

          <SummaryPanel summary={report.summary} />

          <PlotlyChart figure={report.charts?.missingness} dark={dark} />

          <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                <tr>
                  <th className="px-4 py-2.5">Column</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5 text-right">Missing</th>
                  <th className="px-4 py-2.5 text-right">Missing %</th>
                  <th className="px-4 py-2.5 text-right">Unique</th>
                  <th className="px-4 py-2.5 text-right">Min</th>
                  <th className="px-4 py-2.5 text-right">Median</th>
                  <th className="px-4 py-2.5 text-right">Max</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--aae-border)]">
                {report.columns.map((col) => (
                  <tr key={col.name} className="hover:bg-[var(--aae-surface-muted)]/60">
                    <td className="px-4 py-2 font-mono text-xs font-medium">{col.name}</td>
                    <td className="px-4 py-2 text-xs text-[var(--aae-text-muted)]">
                      {col.dtype}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {col.missing_count}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {formatPct(col.missing_ratio)}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {col.unique_count}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {formatNum(col.numeric_stats?.min)}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {formatNum(col.numeric_stats?.median)}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums">
                      {formatNum(col.numeric_stats?.max)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {report.issues.length > 0 ? (
            <div className="rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4">
              <h3 className="text-sm font-semibold">Quality Issues</h3>
              <ul className="mt-2 space-y-2 text-sm">
                {report.issues.map((issue, idx) => (
                  <li
                    key={`${issue.code}-${issue.column ?? "table"}-${idx}`}
                    className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2"
                  >
                    <span className="font-mono text-xs font-semibold text-amber-600 dark:text-amber-400">
                      {issue.code}
                    </span>
                    {issue.column ? (
                      <span className="ml-2 font-mono text-xs text-[var(--aae-text-muted)]">
                        [{issue.column}]
                      </span>
                    ) : null}
                    <p className="mt-0.5 text-xs text-[var(--aae-text-muted)]">
                      {issue.message}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

