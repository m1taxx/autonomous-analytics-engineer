import { useMemo, useState } from "react";
import { FolderOpen, GitCompareArrows, Trash2 } from "lucide-react";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { formatNum } from "../utils/export";
import {
  compareSavedReports,
  type AnalysisKind,
  type SavedAnalysisRecord,
} from "../utils/workspace";

interface WorkspaceViewProps {
  records: SavedAnalysisRecord[];
  onOpen: (record: SavedAnalysisRecord) => void;
  onDelete: (id: string) => void;
  onClearAll: () => void;
}

const KIND_LABELS: Record<AnalysisKind, string> = {
  profile: "Profile",
  validate: "Validation",
  ab: "A/B Experiment",
  retention: "Retention",
  autonomous: "Autonomous",
};

function formatMetric(value: number | string | null): string {
  if (value === null) return "—";
  if (typeof value === "number") return formatNum(value, 4);
  return value;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

export function WorkspaceView({
  records,
  onOpen,
  onDelete,
  onClearAll,
}: WorkspaceViewProps) {
  const [filterKind, setFilterKind] = useState<"all" | AnalysisKind>("all");
  const [leftId, setLeftId] = useState<string>("");
  const [rightId, setRightId] = useState<string>("");

  const filtered = useMemo(
    () =>
      filterKind === "all"
        ? records
        : records.filter((item) => item.kind === filterKind),
    [records, filterKind],
  );

  const leftRecord =
    records.find((r) => r.id === leftId) ?? records[1] ?? records[0] ?? null;
  const rightRecord =
    records.find((r) => r.id === rightId) ?? records[0] ?? null;

  const comparisonRows = useMemo(() => {
    if (!leftRecord || !rightRecord || leftRecord.id === rightRecord.id) return [];
    return compareSavedReports(leftRecord, rightRecord);
  }, [leftRecord, rightRecord]);

  const distinctSources = new Set(records.map((r) => r.sourceName)).size;

  return (
    <section className="space-y-6">
      <div className="aae-glass rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-semibold">
              <FolderOpen className="h-5 w-5 text-[var(--aae-accent)]" />
              Workspace &amp; Reporting
            </h1>
            <p className="text-xs text-[var(--aae-text-muted)]">
              Local-first analysis history, saved report reopening, side-by-side comparison, and JSON/Markdown/PDF exports.
            </p>
          </div>
          {records.length > 0 ? (
            <button
              type="button"
              onClick={onClearAll}
              className="aae-glass inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-rose-600 dark:text-rose-400"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Clear History
            </button>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        <KpiCard label="Saved Runs" value={String(records.length)} />
        <KpiCard label="Datasets" value={String(distinctSources)} />
        <KpiCard
          label="Comparable"
          value={records.length >= 2 ? "Ready" : "Need 2+ runs"}
          tone={records.length >= 2 ? "good" : "default"}
        />
      </div>

      {records.length >= 2 ? (
        <div className="aae-glass space-y-4 rounded-xl p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <GitCompareArrows className="h-4 w-4 text-[var(--aae-accent)]" />
            Compare Two Saved Reports
          </h2>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <label className="space-y-1 text-xs text-[var(--aae-text-muted)]">
              <span>Report A (Baseline)</span>
              <select
                value={leftRecord?.id ?? ""}
                onChange={(e) => setLeftId(e.target.value)}
                className="aae-input w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-xs text-[var(--aae-text)]"
              >
                {records.map((r) => (
                  <option key={r.id} value={r.id}>
                    {KIND_LABELS[r.kind]} · {r.sourceName} · {formatTimestamp(r.createdAt)}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 text-xs text-[var(--aae-text-muted)]">
              <span>Report B (Target)</span>
              <select
                value={rightRecord?.id ?? ""}
                onChange={(e) => setRightId(e.target.value)}
                className="aae-input w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-xs text-[var(--aae-text)]"
              >
                {records.map((r) => (
                  <option key={r.id} value={r.id}>
                    {KIND_LABELS[r.kind]} · {r.sourceName} · {formatTimestamp(r.createdAt)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {comparisonRows.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--aae-border)] text-[var(--aae-text-muted)]">
                  <tr>
                    <th className="py-2 pr-4">Metric</th>
                    <th className="py-2 pr-4">Report A</th>
                    <th className="py-2 pr-4">Report B</th>
                    <th className="py-2">Delta (B − A)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--aae-border)]">
                  {comparisonRows.map((row) => (
                    <tr key={row.metric}>
                      <td className="py-2 pr-4 font-medium">{row.metric}</td>
                      <td className="py-2 pr-4">{formatMetric(row.left)}</td>
                      <td className="py-2 pr-4">{formatMetric(row.right)}</td>
                      <td className="py-2">
                        {row.delta === null
                          ? "—"
                          : `${row.delta > 0 ? "+" : ""}${formatNum(row.delta, 4)}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-[var(--aae-text-muted)]">
              Select two different reports to compare their headline metrics.
            </p>
          )}
        </div>
      ) : null}

      <div className="aae-glass space-y-4 rounded-xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold">Saved Analysis History</h2>
          <select
            aria-label="Filter by analysis type"
            value={filterKind}
            onChange={(e) => setFilterKind(e.target.value as "all" | AnalysisKind)}
            className="aae-input rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-1.5 text-xs"
          >
            <option value="all">All types</option>
            <option value="profile">Profile</option>
            <option value="validate">Validation</option>
            <option value="ab">A/B Experiment</option>
            <option value="retention">Retention</option>
            <option value="autonomous">Autonomous</option>
          </select>
        </div>

        {filtered.length === 0 ? (
          <p className="text-xs text-[var(--aae-text-muted)]">
            No saved reports yet. Run any analysis tab to automatically save it here.
          </p>
        ) : (
          <div className="space-y-3">
            {filtered.map((record) => (
              <div
                key={record.id}
                className="flex flex-col gap-3 rounded-lg border border-[var(--aae-border)] p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold">
                      {KIND_LABELS[record.kind]} · {record.sourceName}
                    </div>
                    <div className="text-xs text-[var(--aae-text-muted)]">
                      {formatTimestamp(record.createdAt)}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => onOpen(record)}
                      className="aae-btn-primary rounded-lg bg-[var(--aae-accent)] px-3 py-1.5 text-xs font-medium text-white"
                    >
                      Open
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${record.sourceName}`}
                      onClick={() => onDelete(record.id)}
                      className="aae-glass inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium text-rose-600 dark:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete
                    </button>
                  </div>
                </div>

                <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-[var(--aae-text-muted)]">
                  {Object.entries(record.metrics).map(([key, val]) => (
                    <span key={key}>
                      <strong className="text-[var(--aae-text)]">{key}:</strong>{" "}
                      {formatMetric(val)}
                    </span>
                  ))}
                </div>

                <ExportButtons
                  baseName={`${record.sourceName.replace(/\.[^.]+$/, "")}-${record.kind}`}
                  data={record.payload}
                  markdown={record.markdown}
                />
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
