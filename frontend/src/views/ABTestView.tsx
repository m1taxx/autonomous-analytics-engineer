import { FlaskConical, Sparkles } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { PlotlyChart } from "../components/PlotlyChart";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import { SummaryPanel } from "../components/SummaryPanel";
import type { ABResponse } from "../types/api";
import {
  abToMarkdown,
  formatNum,
  formatPct,
  formatPValue,
} from "../utils/export";

export interface ABFormState {
  groupCol: string;
  control: string;
  treatment: string;
  propMetrics: string;
  contMetrics: string;
  alpha: string;
  correction: string;
}

interface ABTestViewProps {
  file: File | null;
  dark: boolean;
  summarize: boolean;
  onSummarizeChange: (value: boolean) => void;
  form: ABFormState;
  onFormChange: (next: ABFormState) => void;
  loading: boolean;
  error: string | null;
  report: ABResponse | null;
  onRun: () => void;
}

export function ABTestView({
  file,
  dark,
  summarize,
  onSummarizeChange,
  form,
  onFormChange,
  loading,
  error,
  report,
  onRun,
}: ABTestViewProps) {
  const canRun =
    Boolean(file) &&
    !loading &&
    Boolean(form.groupCol.trim() && form.control.trim() && form.treatment.trim());

  const srmTone =
    report?.srm.status === "ok"
      ? "good"
      : report?.srm.status === "borderline"
        ? "warn"
        : report
          ? "bad"
          : "default";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">A/B Experiment Evaluation</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            SRM diagnostics, two-proportion z-test, Mann-Whitney U, and multiple testing correction
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-surface)] px-3 py-2 text-xs font-medium">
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
              baseName="aae-ab-report"
              data={report}
              markdown={abToMarkdown(report)}
            />
          ) : null}
          <button
            type="button"
            disabled={!canRun}
            onClick={onRun}
            className="inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <FlaskConical className="h-4 w-4" />
            Evaluate A/B
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field
          label="Group column"
          value={form.groupCol}
          placeholder="version"
          onChange={(v) => onFormChange({ ...form, groupCol: v })}
        />
        <Field
          label="Control group"
          value={form.control}
          placeholder="gate_30"
          onChange={(v) => onFormChange({ ...form, control: v })}
        />
        <Field
          label="Treatment group"
          value={form.treatment}
          placeholder="gate_40"
          onChange={(v) => onFormChange({ ...form, treatment: v })}
        />
        <Field
          label="Alpha"
          value={form.alpha}
          placeholder="0.05"
          onChange={(v) => onFormChange({ ...form, alpha: v })}
        />
        <Field
          label="Proportion metrics (CSV)"
          value={form.propMetrics}
          placeholder="retention_1,retention_7"
          onChange={(v) => onFormChange({ ...form, propMetrics: v })}
        />
        <Field
          label="Continuous metrics (CSV)"
          value={form.contMetrics}
          placeholder="sum_gamerounds"
          onChange={(v) => onFormChange({ ...form, contMetrics: v })}
        />
        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
          Correction
          <select
            value={form.correction}
            onChange={(e) => onFormChange({ ...form, correction: e.target.value })}
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
          >
            <option value="holm">holm</option>
            <option value="bonferroni">bonferroni</option>
          </select>
        </label>
      </div>

      {loading ? <LoadingBanner label="Running deterministic A/B tests..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {report ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard
              label="SRM Status"
              value={report.srm.status.toUpperCase()}
              hint={`p = ${formatPValue(report.srm.p_value)}`}
              tone={srmTone}
            />
            {report.srm.groups.map((g) => (
              <KpiCard
                key={g.group}
                label={`Group: ${g.group}`}
                value={g.count.toLocaleString()}
                hint={formatPct(g.share)}
              />
            ))}
            <KpiCard
              label="Correction"
              value={report.correction_method}
              hint={`alpha = ${report.alpha}`}
            />
          </div>

          <SummaryPanel summary={report.summary} />

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <PlotlyChart figure={report.charts?.srm} dark={dark} />
            <PlotlyChart figure={report.charts?.proportions} dark={dark} />
          </div>

          {report.proportion_tests.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Metric</th>
                    <th className="px-4 py-2.5 text-right">Control</th>
                    <th className="px-4 py-2.5 text-right">Treatment</th>
                    <th className="px-4 py-2.5 text-right">Abs Diff</th>
                    <th className="px-4 py-2.5 text-right">p-value</th>
                    <th className="px-4 py-2.5 text-right">Adj. p</th>
                    <th className="px-4 py-2.5">Sig</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--aae-border)]">
                  {report.proportion_tests.map((r) => (
                    <tr key={r.metric}>
                      <td className="px-4 py-2 font-mono text-xs font-medium">{r.metric}</td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPct(r.control_rate)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPct(r.treatment_rate)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPct(r.absolute_diff)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPValue(r.p_value)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPValue(r.adjusted_p_value)}
                      </td>
                      <td className="px-4 py-2 text-xs font-medium">
                        {r.significant ? "Yes" : "No"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {report.continuous_tests.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Continuous Metric</th>
                    <th className="px-4 py-2.5 text-right">Ctrl Median</th>
                    <th className="px-4 py-2.5 text-right">Trt Median</th>
                    <th className="px-4 py-2.5 text-right">Outliers</th>
                    <th className="px-4 py-2.5 text-right">Adj. p</th>
                    <th className="px-4 py-2.5">Sig</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--aae-border)]">
                  {report.continuous_tests.map((r) => (
                    <tr key={r.metric}>
                      <td className="px-4 py-2 font-mono text-xs font-medium">{r.metric}</td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatNum(r.control_median)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatNum(r.treatment_median)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {r.outlier_count}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">
                        {formatPValue(r.adjusted_p_value)}
                      </td>
                      <td className="px-4 py-2 text-xs font-medium">
                        {r.significant ? "Yes" : "No"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

interface FieldProps {
  label: string;
  value: string;
  placeholder: string;
  onChange: (value: string) => void;
}

function Field({ label, value, placeholder, onChange }: FieldProps) {
  return (
    <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
      {label}
      <input
        type="text"
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
      />
    </label>
  );
}
