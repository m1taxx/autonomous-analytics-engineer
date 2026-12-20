import { useState } from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, FlaskConical, Settings2, Sparkles } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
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

  const configuration = (
    <details className="aae-config aae-glass overflow-hidden rounded-2xl" open={!report}>
      <summary className="aae-photo flex min-h-20 items-center justify-between gap-3 rounded-xl p-4">
        <span className="flex items-center gap-3">
          <Settings2 className="h-5 w-5 shrink-0 text-[var(--aae-accent)]" />
          <span>
            <span className="block text-sm font-semibold">Configuration</span>
            <span className="block text-xs text-[var(--aae-text-muted)]">
              {form.groupCol || "Group"} · {form.correction} · α {form.alpha}
            </span>
          </span>
        </span>
        <ChevronDown className="h-4 w-4 shrink-0" />
      </summary>
      <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2">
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
    </details>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="aae-page-title">A/B Experiment Evaluation</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            {report ? `${report.control_group} vs ${report.treatment_group}` : "Compare groups using deterministic statistical tests."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="aae-glass inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[var(--aae-surface)] px-3 py-2 text-xs font-medium">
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
            className="aae-glass-action inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <FlaskConical className="h-4 w-4" />
            Evaluate A/B
          </button>
        </div>
      </div>

      {!report ? configuration : null}

      {loading ? <LoadingBanner label="Running deterministic A/B tests..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {report ? (
        <>
          <div role="status" className={`flex flex-wrap items-center gap-2 rounded-xl border px-4 py-3 text-sm ${srmTone === "good" ? "border-emerald-500/35 text-emerald-700 dark:text-emerald-300" : "border-amber-500/45 text-amber-800 dark:text-amber-300"}`}>
            {srmTone === "good" ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
            <strong>SRM: {report.srm.status}</strong>
            <span>· p = {formatPValue(report.srm.p_value)}</span>
            {srmTone !== "good" ? <span className="text-[var(--aae-text-muted)]">Interpret results with caution.</span> : null}
          </div>

          <div className="aae-experiment-grid">
            <div className="aae-data-panel min-w-0">
              <h3 className="text-lg font-semibold">Proportion comparison</h3>
              <p className="mb-5 text-xs text-[var(--aae-text-muted)]">Rates by experiment group</p>
              {report.proportion_tests.length ? (
                <>
                  <div className="mb-4 flex flex-wrap gap-x-5 gap-y-2 text-xs">
                    <span className="flex items-center gap-2"><span className="aae-bar-control h-3 w-3 rounded-sm" />{report.control_group} (control)</span>
                    <span className="flex items-center gap-2"><span className="aae-bar-treatment h-3 w-3 rounded-sm" />{report.treatment_group} (treatment)</span>
                  </div>
                  <div className="aae-bars">
                    {report.proportion_tests.map((metric) => (
                      <div key={metric.metric} className="min-w-0">
                        <p className="mb-2 break-words font-mono text-xs font-medium">{metric.metric}</p>
                        {([["control", metric.control_rate], ["treatment", metric.treatment_rate]] as const).map(([group, rate]) => (
                          <div key={group} className="mb-1 grid grid-cols-[minmax(0,1fr)_4.2rem] items-center gap-2">
                            <div className="aae-bar-track" aria-hidden="true">
                              {rate !== null && Number.isFinite(rate) ? <div className={`aae-bar-fill aae-bar-${group}`} style={{ width: `${Math.min(100, Math.max(0, rate * 100))}%` }} /> : null}
                            </div>
                            <span aria-label={`${metric.metric} ${group}: ${formatPct(rate)}`} className="text-right text-xs tabular-nums">{formatPct(rate)}</span>
                          </div>
                        ))}
                      </div>
                    ))}
                    <div className="grid grid-cols-[minmax(0,1fr)_4.2rem] gap-2" aria-hidden="true">
                      <div className="flex justify-between text-[10px] text-[var(--aae-text-muted)]"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div>
                    </div>
                  </div>
                </>
              ) : <p className="py-6 text-sm text-[var(--aae-text-muted)]">No proportion metrics in this report.</p>}
            </div>
            <div className="flex min-w-0 flex-col gap-4">
              <div className="aae-data-panel">
                <h3 className="text-base font-semibold">Group allocation</h3>
                <div className="mt-3 grid grid-cols-2 gap-3">
                  {report.srm.groups.map((g) => (
                    <div key={g.group} className="min-w-0">
                      <p className="text-xl font-medium tabular-nums">{g.count.toLocaleString()}</p>
                      <p className="break-words text-xs text-[var(--aae-text-muted)]">{g.group} · {formatPct(g.share)}</p>
                    </div>
                  ))}
                </div>
                <div className="aae-allocation-track mt-4 flex h-4 overflow-hidden rounded-full bg-[var(--aae-surface-muted)]" aria-hidden="true">
                  {report.srm.groups.map((g, i) => <span key={g.group} className={i === 0 ? "aae-bar-control" : "aae-bar-treatment"} style={{width: `${Math.min(100, Math.max(0, g.share * 100))}%`}} />)}
                </div>
                <p className="mt-3 text-xs text-[var(--aae-text-muted)]">Expected ratio: {report.srm.expected_ratio.join(" : ")}</p>
                <p className="mt-1 text-xs text-[var(--aae-text-muted)]">{report.correction_method} correction · α {report.alpha}</p>
              </div>
              {configuration}
            </div>
          </div>
          <SummaryPanel summary={report.summary} />

          {report.proportion_tests.length > 0 ? (
            <div className="overflow-x-auto rounded-xl bg-[var(--aae-surface)]">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Metric</th>
                    <th className="px-4 py-2.5 text-right">Control</th>
                    <th className="px-4 py-2.5 text-right">Treatment</th>
                    <th className="px-4 py-2.5 text-right">Diff (pp)</th>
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
                        {r.absolute_diff === null ? "—" : (r.absolute_diff * 100).toFixed(2)}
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
            <div className="overflow-x-auto rounded-xl bg-[var(--aae-surface)]">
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
          <ExperimentDiagnostics charts={report.charts} dark={dark} />
          <p className="break-words text-xs text-[var(--aae-text-muted)]">Data source: {report.source_name}</p>
        </>
      ) : null}
    </div>
  );
}

function ExperimentDiagnostics({ charts, dark }: {
  charts: ABResponse["charts"];
  dark: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details className="aae-data-panel" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="text-sm font-medium">Interactive charts and SRM diagnostics</summary>
      {open && (
        <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2">
          <PlotlyChart figure={charts?.srm} dark={dark} />
          <PlotlyChart figure={charts?.proportions} dark={dark} />
        </div>
      )}
    </details>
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

