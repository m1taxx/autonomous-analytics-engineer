import { Sparkles } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import { SummaryPanel } from "../components/SummaryPanel";
import type { AutonomousResponse } from "../types/api";
import { autonomousToMarkdown, formatNum, formatPct } from "../utils/export";

interface AutonomousAnalysisViewProps {
  file: File | null;
  question: string;
  onQuestionChange: (value: string) => void;
  summarize: boolean;
  onSummarizeChange: (value: boolean) => void;
  loading: boolean;
  error: string | null;
  report: AutonomousResponse | null;
  onRun: () => void;
}

const SEVERITY_CLASS: Record<"low" | "medium" | "high", string> = {
  low: "text-emerald-600 dark:text-emerald-400",
  medium: "text-amber-600 dark:text-amber-400",
  high: "text-rose-600 dark:text-rose-400",
};

export function AutonomousAnalysisView({
  file,
  question,
  onQuestionChange,
  summarize,
  onSummarizeChange,
  loading,
  error,
  report,
  onRun,
}: AutonomousAnalysisViewProps) {
  const executedCount =
    report?.selected_tests.filter((t) => t.status === "executed").length ?? 0;

  return (
    <section className="space-y-6">
      <div className="aae-glass rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-semibold">
              <Sparkles className="h-5 w-5 text-[var(--aae-accent)]" />
              Autonomous Analysis
            </h1>
            <p className="text-xs text-[var(--aae-text-muted)]">
              Auto-EDA, anomaly scan, rule-based test selection, and deterministic LangGraph execution.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-xs text-[var(--aae-text-muted)]">
              <input
                type="checkbox"
                checked={summarize}
                onChange={(e) => onSummarizeChange(e.target.checked)}
                className="accent-[var(--aae-accent)]"
              />
              AI Insights
            </label>
            <button
              type="button"
              disabled={!file || loading}
              onClick={onRun}
              className="aae-btn-primary rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
            >
              Run Autonomous Analysis
            </button>
          </div>
        </div>

        <div>
          <label
            htmlFor="aae-autonomous-question"
            className="mb-1.5 block text-xs font-medium text-[var(--aae-text-muted)]"
          >
            Business question (optional, EN/RU)
          </label>
          <textarea
            id="aae-autonomous-question"
            rows={2}
            value={question}
            onChange={(e) => onQuestionChange(e.target.value)}
            placeholder="e.g. Did conversion improve in the A/B test and are there revenue anomalies?"
            className="aae-input w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm"
          />
        </div>
      </div>

      {loading ? <LoadingBanner label="Running autonomous EDA and statistical checks..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {report ? (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-[var(--aae-text-muted)]">
              Results: {report.source_name}
            </h2>
            <ExportButtons
              baseName={`${report.source_name.replace(/\.[^.]+$/, "")}-autonomous`}
              data={report}
              markdown={autonomousToMarkdown(report)}
            />
          </div>

          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <KpiCard label="Rows" value={report.rows.toLocaleString()} />
            <KpiCard
              label="Quality Findings"
              value={String(report.quality_findings.length)}
              tone={report.quality_findings.some((f) => f.severity === "high") ? "bad" : "default"}
            />
            <KpiCard
              label="Anomaly Columns"
              value={String(report.anomalies.length)}
              tone={report.anomalies.length > 0 ? "warn" : "good"}
            />
            <KpiCard
              label="Tests Executed"
              value={`${executedCount} / ${report.selected_tests.length}`}
              tone="good"
            />
          </div>

          {report.summary ? <SummaryPanel summary={report.summary} /> : null}

          <div className="aae-glass rounded-xl p-5">
            <h3 className="mb-3 text-sm font-semibold">Analysis Plan</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--aae-border)] text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="py-2 pr-4">Test</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Priority</th>
                    <th className="py-2">Rationale</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--aae-border)]">
                  {report.selected_tests.map((test) => (
                    <tr key={test.test_id}>
                      <td className="py-2 pr-4 font-medium">{test.name}</td>
                      <td className="py-2 pr-4">{test.status}</td>
                      <td className="py-2 pr-4">{test.priority}</td>
                      <td className="py-2 text-[var(--aae-text-muted)]">{test.rationale}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {report.anomalies.length > 0 ? (
            <div className="aae-glass rounded-xl p-5">
              <h3 className="mb-3 text-sm font-semibold">Numeric Anomalies</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--aae-border)] text-[var(--aae-text-muted)]">
                    <tr>
                      <th className="py-2 pr-4">Column</th>
                      <th className="py-2 pr-4">IQR Outliers</th>
                      <th className="py-2 pr-4">%</th>
                      <th className="py-2 pr-4">Z-Score Extremes</th>
                      <th className="py-2 pr-4">Severity</th>
                      <th className="py-2">Samples</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--aae-border)]">
                    {report.anomalies.map((item) => (
                      <tr key={item.column}>
                        <td className="py-2 pr-4 font-medium">{item.column}</td>
                        <td className="py-2 pr-4">{item.iqr_outlier_count}</td>
                        <td className="py-2 pr-4">{formatPct(item.iqr_outlier_ratio)}</td>
                        <td className="py-2 pr-4">{item.zscore_outlier_count}</td>
                        <td className={`py-2 pr-4 font-medium ${SEVERITY_CLASS[item.severity]}`}>
                          {item.severity}
                        </td>
                        <td className="py-2 text-[var(--aae-text-muted)]">
                          {item.sample_values.join(", ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="aae-glass rounded-xl p-5">
              <h3 className="mb-3 text-sm font-semibold">Data Quality Findings</h3>
              {report.quality_findings.length === 0 ? (
                <p className="text-xs text-[var(--aae-text-muted)]">
                  No major data-quality issues detected.
                </p>
              ) : (
                <ul className="space-y-2 text-xs">
                  {report.quality_findings.map((finding, idx) => (
                    <li key={`${finding.code}-${finding.column ?? "table"}-${idx}`}>
                      <span className={`font-semibold ${SEVERITY_CLASS[finding.severity]}`}>
                        [{finding.severity}]
                      </span>{" "}
                      <span className="font-medium">{finding.code}</span>{" "}
                      <span className="text-[var(--aae-text-muted)]">
                        ({finding.column ?? "table"}): {finding.message}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="aae-glass rounded-xl p-5">
              <h3 className="mb-3 text-sm font-semibold">Top Numeric Correlations</h3>
              {report.correlations.length === 0 ? (
                <p className="text-xs text-[var(--aae-text-muted)]">
                  No moderate or strong numeric correlations found.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--aae-border)] text-[var(--aae-text-muted)]">
                      <tr>
                        <th className="py-2 pr-4">Pair</th>
                        <th className="py-2 pr-4">Pearson r</th>
                        <th className="py-2 pr-4">Strength</th>
                        <th className="py-2">n</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--aae-border)]">
                      {report.correlations.map((corr) => (
                        <tr key={`${corr.column_a}-${corr.column_b}`}>
                          <td className="py-2 pr-4 font-medium">
                            {corr.column_a} vs {corr.column_b}
                          </td>
                          <td className="py-2 pr-4">{formatNum(corr.pearson_r, 3)}</td>
                          <td className="py-2 pr-4">{corr.strength}</td>
                          <td className="py-2">{corr.sample_size}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {report.execution_notes.length > 0 ? (
            <div className="aae-glass rounded-xl p-5">
              <h3 className="mb-2 text-sm font-semibold">Execution Notes</h3>
              <ul className="list-disc space-y-1 pl-5 text-xs text-[var(--aae-text-muted)]">
                {report.execution_notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
