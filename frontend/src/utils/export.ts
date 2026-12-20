import type {
  ABResponse,
  ProfileResponse,
  RetentionResponse,
  SqlQueryResponse,
  SummaryResult,
  ValidationResponse,
} from "../types/api";

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(2)}%`;
}

export function formatNum(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (Math.abs(value) >= 1000) return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return value.toFixed(digits).replace(/(\.\d*?[1-9])0+$|\.0+$/, "$1");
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

// Keep untrusted report values inside a single Markdown table cell or text line.
export function escapeMarkdownCell(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/[\\|*`\[\]]/g, "\\$&")
    .replace(/\r\n|[\r\n\u2028\u2029]/g, "<br>");
}

function summaryLines(summary?: SummaryResult): string[] {
  if (!summary) return [];
  return [
    "## AI Insights",
    "",
    `- Source: ${summary.used_fallback ? "Deterministic fallback" : "LLM-generated summary"}`,
    ...(summary.used_fallback && summary.fallback_reason
      ? [`- Reason: ${escapeMarkdownCell(summary.fallback_reason)}`]
      : []),
    "",
    ...summary.text.split(/\r\n|[\r\n\u2028\u2029]/).map(
      (line) => `> ${escapeMarkdownCell(line)}`,
    ),
    "",
  ];
}

export function profileToMarkdown(report: ProfileResponse): string {
  return [
    `# Dataset Profile: ${escapeMarkdownCell(report.info.source_name)}`,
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
        `| ${escapeMarkdownCell(c.name)} | ${escapeMarkdownCell(c.dtype)} | ${c.missing_count} | ${formatPct(c.missing_ratio)} | ${c.unique_count} |`,
    ),
    "",
    "## Quality Issues",
    "",
    ...(report.issues.length
      ? report.issues.map(
          (issue) =>
            `- **${escapeMarkdownCell(issue.severity)} — ${escapeMarkdownCell(issue.code)}** (${escapeMarkdownCell(issue.column ?? "table")}): ${escapeMarkdownCell(issue.message)}`,
        )
      : ["No issues found."]),
    "",
    ...summaryLines(report.summary),
  ].join("\n");
}

export function validationToMarkdown(report: ValidationResponse): string {
  return [
    `# Schema Validation: ${escapeMarkdownCell(report.schema_name)}`,
    "",
    `- Source: ${escapeMarkdownCell(report.source_name)}`,
    `- Status: ${report.is_valid ? "VALID" : "INVALID"}`,
    `- Total rows: ${report.total_rows}`,
    `- Violations: ${report.violation_count}`,
    "",
    ...report.violations.map(
      (v) => `- **${escapeMarkdownCell(v.code)}** (${escapeMarkdownCell(v.column ?? "table")}): ${escapeMarkdownCell(v.message)} (count: ${v.count})`,
    ),
    "",
  ].join("\n");
}

export function abToMarkdown(report: ABResponse): string {
  return [
    `# A/B Experiment: ${escapeMarkdownCell(report.source_name)}`,
    "",
    `- Groups: ${escapeMarkdownCell(report.control_group)} vs ${escapeMarkdownCell(report.treatment_group)}`,
    `- SRM status: ${escapeMarkdownCell(report.srm.status)} (p = ${formatPValue(report.srm.p_value)})`,
    `- Correction: ${escapeMarkdownCell(report.correction_method)} (alpha = ${report.alpha})`,
    "",
    "## Proportion Tests",
    "",
    "| Metric | Control | Treatment | Diff | Adj. p | Significant |",
    "| --- | ---: | ---: | ---: | ---: | --- |",
    ...report.proportion_tests.map(
      (r) =>
        `| ${escapeMarkdownCell(r.metric)} | ${formatPct(r.control_rate)} | ${formatPct(r.treatment_rate)} | ${formatPct(r.absolute_diff)} | ${formatPValue(r.adjusted_p_value)} | ${r.significant ? "yes" : "no"} |`,
    ),
    "",
    "## Continuous Tests",
    "",
    ...(report.continuous_tests.length
      ? [
          "| Metric | Control n | Treatment n | Control median | Treatment median | Mann–Whitney U | p-value | Adj. p | Significant |",
          "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
          ...report.continuous_tests.map(
            (r) =>
              `| ${escapeMarkdownCell(r.metric)} | ${r.control_size} | ${r.treatment_size} | ${formatNum(r.control_median)} | ${formatNum(r.treatment_median)} | ${formatNum(r.u_stat)} | ${formatPValue(r.p_value)} | ${formatPValue(r.adjusted_p_value)} | ${r.significant ? "yes" : "no"} |`,
          ),
        ]
      : ["No continuous tests."]),
    "",
    ...summaryLines(report.summary),
  ].join("\n");
}

export function retentionToMarkdown(report: RetentionResponse): string {
  return [
    `# Retention Report: ${escapeMarkdownCell(report.source_name)}`,
    "",
    `- Total users: ${report.total_users}`,
    `- Cohorts: ${report.cohorts.length}`,
    "",
    "## Overall Retention",
    "",
    "| Window | Size | Retained | Rate |",
    "| --- | ---: | ---: | ---: |",
    ...report.overall_windows.map(
      (w) => `| ${escapeMarkdownCell(w.label)} | ${w.cohort_size} | ${w.retained_count} | ${formatPct(w.rate)} |`,
    ),
    "",
    "## Cohort Retention",
    "",
    ...(report.cohorts.length
      ? [
          "| Cohort | Cohort size | Empty | Window | Size | Retained | Rate |",
          "| --- | ---: | --- | --- | ---: | ---: | ---: |",
          ...report.cohorts.flatMap((c) => {
            const prefix = `| ${escapeMarkdownCell(c.cohort_key)} | ${c.cohort_size} | ${c.is_empty ? "yes" : "no"} |`;
            return c.windows.length
              ? c.windows.map(
                  (w) => `${prefix} ${escapeMarkdownCell(w.label)} | ${w.cohort_size} | ${w.retained_count} | ${formatPct(w.rate)} |`,
                )
              : [`${prefix} — | — | — | — |`];
          }),
        ]
      : ["No cohorts."]),
    "",
    ...summaryLines(report.summary),
  ].join("\n");
}

export function sqlResultToMarkdown(res: SqlQueryResponse): string {
  const header = `| ${res.columns.map(escapeMarkdownCell).join(" | ")} |`;
  const sep = `| ${res.columns.map(() => "---").join(" | ")} |`;
  const rows = res.rows.map(
    (row) => `| ${row.map((cell) => (cell === null ? "—" : escapeMarkdownCell(String(cell)))).join(" | ")} |`,
  );
  return [
    `# SQL Query Result (${res.row_count} rows)`,
    ...(res.truncated ? ["", "Results truncated."] : []),
    "", header, sep, ...rows, "",
  ].join("\n");
}

export function autonomousToMarkdown(
  report: import("../types/api").AutonomousResponse,
): string {
  const lines = [
    `# Autonomous Analysis: ${escapeMarkdownCell(report.source_name)}`,
    "",
    ...(report.question ? [`- Question: ${escapeMarkdownCell(report.question)}`] : []),
    `- Rows: ${report.rows}`,
    `- Columns: ${report.columns}`,
    `- Duplicate rows: ${report.duplicate_rows}`,
    `- Quality findings: ${report.quality_findings.length}`,
    `- Columns with anomalies: ${report.anomalies.length}`,
    "",
  ];
  if (report.selected_tests.length > 0) {
    lines.push(
      "## Analysis Plan",
      "",
      "| Test | Status | Priority | Rationale |",
      "| --- | --- | ---: | --- |",
      ...report.selected_tests.map(
        (t) =>
          `| ${escapeMarkdownCell(t.name)} | ${t.status} | ${t.priority} | ${escapeMarkdownCell(t.rationale)} |`,
      ),
      "",
    );
  }
  if (report.quality_findings.length > 0) {
    lines.push(
      "## Data Quality Findings",
      "",
      ...report.quality_findings.map(
        (f) =>
          `- **[${f.severity}] ${escapeMarkdownCell(f.code)}** (${escapeMarkdownCell(f.column ?? "table")}): ${escapeMarkdownCell(f.message)}`,
      ),
      "",
    );
  }
  if (report.anomalies.length > 0) {
    lines.push(
      "## Numeric Anomalies",
      "",
      "| Column | IQR Outliers | % | Z-Score Extremes | Severity |",
      "| --- | ---: | ---: | ---: | --- |",
      ...report.anomalies.map(
        (a) =>
          `| ${escapeMarkdownCell(a.column)} | ${a.iqr_outlier_count} | ${formatPct(a.iqr_outlier_ratio)} | ${a.zscore_outlier_count} | ${a.severity} |`,
      ),
      "",
    );
  }
  if (report.correlations.length > 0) {
    lines.push(
      "## Top Correlations",
      "",
      "| Column A | Column B | Pearson r | Strength | n |",
      "| --- | --- | ---: | --- | ---: |",
      ...report.correlations.map(
        (c) =>
          `| ${escapeMarkdownCell(c.column_a)} | ${escapeMarkdownCell(c.column_b)} | ${formatNum(c.pearson_r, 3)} | ${c.strength} | ${c.sample_size} |`,
      ),
      "",
    );
  }
  if (report.summary) {
    lines.push(
      "## AI Insights",
      "",
      report.summary.text,
      "",
      report.summary.used_fallback
        ? `_Deterministic fallback used: ${report.summary.fallback_reason ?? "LLM unavailable"}._`
        : `_Generated by ${report.summary.usage.provider} (${report.summary.usage.model})._`,
      "",
    );
  }
  return lines.join("\n");
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function buildPrintableReportHtml(title: string, markdown: string): string {
  const safeTitle = escapeHtml(title);
  const safeBody = escapeHtml(markdown);
  return [
    "<!doctype html>",
    '<html lang="en"><head><meta charset="utf-8">',
    `<title>${safeTitle}</title>`,
    "<style>",
    "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#111827;margin:24px;line-height:1.5;}",
    "h1{font-size:18px;margin:0 0 12px;border-bottom:1px solid #d1d5db;padding-bottom:6px;}",
    "pre{white-space:pre-wrap;word-break:break-word;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;background:#f9fafb;padding:12px;border:1px solid #e5e7eb;border-radius:6px;}",
    "@media print{body{margin:12px;}pre{background:#fff;border:none;padding:0;}}",
    "</style></head><body>",
    `<h1>${safeTitle}</h1>`,
    `<pre>${safeBody}</pre>`,
    "</body></html>",
  ].join("");
}

export function exportPdfReport(title: string, markdown: string): void {
  const html = buildPrintableReportHtml(title, markdown);
  const iframe = document.createElement("iframe");
  iframe.setAttribute("aria-hidden", "true");
  iframe.style.position = "fixed";
  iframe.style.right = "0";
  iframe.style.bottom = "0";
  iframe.style.width = "0";
  iframe.style.height = "0";
  iframe.style.border = "0";
  document.body.appendChild(iframe);

  const win = iframe.contentWindow;
  if (!win) {
    iframe.remove();
    return;
  }
  win.document.open();
  win.document.write(html);
  win.document.close();
  win.focus();
  win.print();
  window.setTimeout(() => iframe.remove(), 1000);
}
