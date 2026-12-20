import type {
  ABResponse,
  AutonomousResponse,
  ProfileResponse,
  RetentionResponse,
  ValidationResponse,
} from "../types/api";

export type AnalysisKind = "profile" | "validate" | "ab" | "retention" | "autonomous";

export type MetricValue = number | string | null;

export interface SavedAnalysisRecord {
  id: string;
  kind: AnalysisKind;
  title: string;
  sourceName: string;
  createdAt: string;
  metrics: Record<string, MetricValue>;
  payload: unknown;
  markdown: string;
}

export interface MetricComparisonRow {
  metric: string;
  left: MetricValue;
  right: MetricValue;
  delta: number | null;
}

export const WORKSPACE_STORAGE_KEY = "aae-workspace-history-v1";
export const MAX_WORKSPACE_RECORDS = 50;

export function loadWorkspaceHistory(): SavedAnalysisRecord[] {
  try {
    const raw = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is SavedAnalysisRecord =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof item.id === "string" &&
        typeof item.kind === "string" &&
        typeof item.sourceName === "string" &&
        typeof item.createdAt === "string",
    );
  } catch {
    return [];
  }
}

function persistWorkspaceHistory(records: SavedAnalysisRecord[]): void {
  try {
    window.localStorage.setItem(
      WORKSPACE_STORAGE_KEY,
      JSON.stringify(records.slice(0, MAX_WORKSPACE_RECORDS)),
    );
  } catch {
    // Ignore storage quota or privacy-mode errors.
  }
}

export function extractProfileMetrics(report: ProfileResponse): Record<string, MetricValue> {
  return {
    Rows: report.info.rows,
    Columns: report.info.columns,
    "Duplicate Rows": report.duplicate_rows,
    "Quality Issues": report.issues.length,
  };
}

export function extractValidationMetrics(
  report: ValidationResponse,
): Record<string, MetricValue> {
  return {
    Rows: report.total_rows,
    Status: report.is_valid ? "VALID" : "INVALID",
    Violations: report.violation_count,
  };
}

export function extractABMetrics(report: ABResponse): Record<string, MetricValue> {
  const significantProps = report.proportion_tests.filter((t) => t.significant).length;
  const significantCont = report.continuous_tests.filter((t) => t.significant).length;
  return {
    "SRM Status": report.srm.status,
    "SRM p-value": report.srm.p_value,
    "Proportion Tests": report.proportion_tests.length,
    "Significant Metrics": significantProps + significantCont,
  };
}

export function extractRetentionMetrics(
  report: RetentionResponse,
): Record<string, MetricValue> {
  const metrics: Record<string, MetricValue> = {
    Users: report.total_users,
    Cohorts: report.cohorts.length,
  };
  for (const win of report.overall_windows) {
    metrics[`${win.label} Rate`] = win.rate;
  }
  return metrics;
}

export function extractAutonomousMetrics(
  report: AutonomousResponse,
): Record<string, MetricValue> {
  return {
    Rows: report.rows,
    Columns: report.columns,
    "Quality Findings": report.quality_findings.length,
    "Anomaly Columns": report.anomalies.length,
    "Selected Tests": report.selected_tests.length,
    Correlations: report.correlations.length,
  };
}

function makeRecordId(): string {
  const rand = Math.random().toString(36).slice(2, 8);
  return `${Date.now().toString(36)}-${rand}`;
}

export function saveAnalysisRecord(
  current: SavedAnalysisRecord[],
  input: Omit<SavedAnalysisRecord, "id" | "createdAt">,
): SavedAnalysisRecord[] {
  const next: SavedAnalysisRecord = {
    ...input,
    id: makeRecordId(),
    createdAt: new Date().toISOString(),
  };
  const updated = [next, ...current].slice(0, MAX_WORKSPACE_RECORDS);
  persistWorkspaceHistory(updated);
  return updated;
}

export function deleteAnalysisRecord(
  current: SavedAnalysisRecord[],
  id: string,
): SavedAnalysisRecord[] {
  const updated = current.filter((item) => item.id !== id);
  persistWorkspaceHistory(updated);
  return updated;
}

export function clearWorkspaceHistory(): SavedAnalysisRecord[] {
  try {
    window.localStorage.removeItem(WORKSPACE_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
  return [];
}

export function compareSavedReports(
  left: SavedAnalysisRecord,
  right: SavedAnalysisRecord,
): MetricComparisonRow[] {
  const keys = Array.from(
    new Set([...Object.keys(left.metrics), ...Object.keys(right.metrics)]),
  );
  return keys.map((metric) => {
    const lVal = metric in left.metrics ? left.metrics[metric] : null;
    const rVal = metric in right.metrics ? right.metrics[metric] : null;
    const delta =
      typeof lVal === "number" &&
      Number.isFinite(lVal) &&
      typeof rVal === "number" &&
      Number.isFinite(rVal)
        ? rVal - lVal
        : null;
    return { metric, left: lVal, right: rVal, delta };
  });
}
