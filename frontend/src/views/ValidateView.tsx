import { ShieldCheck } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import type { ValidationResponse } from "../types/api";
import { validationToMarkdown } from "../utils/export";

export const DEFAULT_SCHEMA_JSON = JSON.stringify(
  {
    name: "dataset_contract",
    strict_columns: false,
    columns: [
      { name: "user_id", dtype: "int", nullable: false, unique: true },
    ],
  },
  null,
  2,
);

interface ValidateViewProps {
  file: File | null;
  schemaJson: string;
  onSchemaChange: (value: string) => void;
  loading: boolean;
  error: string | null;
  report: ValidationResponse | null;
  onRun: () => void;
}

export function ValidateView({
  file,
  schemaJson,
  onSchemaChange,
  loading,
  error,
  report,
  onRun,
}: ValidateViewProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="aae-page-title">Schema Validation</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            Validate column types, nullability, bounds, allowed values, and uniqueness
          </p>
        </div>
        <div className="flex items-center gap-2">
          {report ? (
            <ExportButtons
              baseName="aae-validation"
              data={report}
              markdown={validationToMarkdown(report)}
            />
          ) : null}
          <button
            type="button"
            disabled={!file || loading || !schemaJson.trim()}
            onClick={onRun}
            className="aae-glass-action inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <ShieldCheck className="h-4 w-4" />
            Validate Schema
          </button>
        </div>
      </div>

      <label className="block rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4">
        <span className="text-xs font-medium uppercase tracking-wide text-[var(--aae-text-muted)]">
          JSON Schema Contract
        </span>
        <textarea
          rows={9}
          value={schemaJson}
          onChange={(e) => onSchemaChange(e.target.value)}
          spellCheck={false}
          className="mt-2 w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] p-3 font-mono text-xs text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
        />
      </label>

      {loading ? <LoadingBanner label="Validating schema contract..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {report ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard
              label="Status"
              value={report.is_valid ? "Valid" : "Invalid"}
              tone={report.is_valid ? "good" : "bad"}
            />
            <KpiCard label="Total Rows" value={report.total_rows.toLocaleString()} />
            <KpiCard label="Checked Columns" value={report.checked_columns} />
            <KpiCard
              label="Violations"
              value={report.violation_count}
              tone={report.violation_count > 0 ? "bad" : "good"}
            />
          </div>

          {report.violations.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Code</th>
                    <th className="px-4 py-2.5">Column</th>
                    <th className="px-4 py-2.5">Message</th>
                    <th className="px-4 py-2.5 text-right">Count</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--aae-border)]">
                  {report.violations.map((v, idx) => (
                    <tr key={`${v.code}-${v.column ?? "table"}-${idx}`}>
                      <td className="px-4 py-2 font-mono text-xs text-rose-600 dark:text-rose-400">
                        {v.code}
                      </td>
                      <td className="px-4 py-2 font-mono text-xs">
                        {v.column ?? "—"}
                      </td>
                      <td className="px-4 py-2 text-xs">{v.message}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{v.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 text-sm text-emerald-700 dark:text-emerald-300">
              All schema contract checks passed with zero violations.
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}

