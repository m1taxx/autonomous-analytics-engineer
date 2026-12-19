import type {
  ABResponse,
  ProfileResponse,
  RetentionResponse,
  ValidationResponse,
} from "../types/api";

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(2)}%`;
}

export function formatNum(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (Math.abs(value) >= 1000) return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return value.toFixed(digits).replace(/\.?0+$/, "");
}

export function formatPValue(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (value < 0.0001) return value.toExponential(2);
  return value.toFixed(4);
}

export function downloadTextFile(
  filename: string,
  content: string,
  mimeType: string,
): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function exportJsonReport(filename: string, data: unknown): void {
  downloadTextFile(
    filename,
    `${JSON.stringify(data, null, 2)}\n`,
    "application/json;charset=utf-8",
  );
}

export function profileToMarkdown(report: ProfileResponse): string {
  const lines = [
    `# Dataset Profile: ${report.info.source_name}`,
    "",
    `- Rows: ${report.info.rows}`,
    `- Columns: ${report.info.columns}`,
    `- Duplicate rows: ${report.duplicate_rows}`,
    `- Quality issues: ${report.issues.length}`,
    "",
    "| Column | Type | Missing | Missing % | Unique |",
    "| --- | --- | ---: | ---: | ---: |",
    ...report.columns.map(
      (c) =>
        `| ${c.name} | ${c.dtype} | ${c.missing_count} | ${formatPct(c.missing_ratio)} | ${c.unique_count} |`,
    ),
    "",
  ];
  return lines.join("\n");
}

export function validationToMarkdown(report: ValidationResponse): string {
  const lines = [
    `# Schema Validation: ${report.schema_name}`,
    "",
    `- Source: ${report.source_name}`,
    `- Status: ${report.is_valid ? "VALID" : "INVALID"}`,
    `- Total rows: ${report.total_rows}`,
    `- Violations: ${report.violation_count}`,
    "",
    ...report.violations.map(
      (v) => `- **${v.code}** (${v.column ?? "table"}): ${v.message} (count: ${v.count})`,
    ),
    "",
  ];
  return lines.join("\n");
}

export function abToMarkdown(report: ABResponse): string {
  const lines = [
    `# A/B Experiment: ${report.source_name}`,
    "",
    `- Groups: ${report.control_group} vs ${report.treatment_group}`,
    `- SRM status: ${report.srm.status} (p = ${formatPValue(report.srm.p_value)})`,
    `- Correction: ${report.correction_method} (alpha = ${report.alpha})`,
    "",
    "## Proportion Tests",
    "",
    "| Metric | Control | Treatment | Diff | Adj. p | Significant |",
    "| --- | ---: | ---: | ---: | ---: | --- |",
    ...report.proportion_tests.map(
      (r) =>
        `| ${r.metric} | ${formatPct(r.control_rate)} | ${formatPct(r.treatment_rate)} | ${formatPct(r.absolute_diff)} | ${formatPValue(r.adjusted_p_value)} | ${r.significant ? "yes" : "no"} |`,
    ),
    "",
  ];
  return lines.join("\n");
}

export function retentionToMarkdown(report: RetentionResponse): string {
  const lines = [
    `# Retention Report: ${report.source_name}`,
    "",
    `- Total users: ${report.total_users}`,
    `- Cohorts: ${report.cohorts.length}`,
    "",
    "| Window | Size | Retained | Rate |",
    "| --- | ---: | ---: | ---: |",
    ...report.overall_windows.map(
      (w) => `| ${w.label} | ${w.cohort_size} | ${w.retained_count} | ${formatPct(w.rate)} |`,
    ),
    "",
  ];
  return lines.join("\n");
}
