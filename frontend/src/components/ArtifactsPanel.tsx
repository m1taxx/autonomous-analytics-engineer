import { useEffect, useMemo, useState } from "react";
import { AnalyticalReportView } from "./AnalyticalReportView";
import { DashboardView } from "./DashboardView";
import { PlotlyChart } from "./PlotlyChart";
import type { ArtifactRecord, ArtifactVersion } from "../types/api";

interface ArtifactsPanelProps {
  artifacts: ArtifactRecord[];
  dark: boolean;
  onClose?: () => void;
  onRequestEdit?: (artifact: ArtifactRecord) => void;
}

function downloadFile(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function exportVersion(artifact: ArtifactRecord, version: ArtifactVersion): void {
  const slug = artifact.title.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || artifact.id;
  if (version.dashboard) {
    downloadFile(
      `${slug}_v${version.version}.json`,
      JSON.stringify(version.dashboard, null, 2),
      "application/json;charset=utf-8",
    );
    return;
  }
  if (version.sql) {
    downloadFile(`${slug}_v${version.version}.sql`, version.sql, "text/plain;charset=utf-8");
    return;
  }
  if (version.markdown) {
    downloadFile(`${slug}_v${version.version}.md`, version.markdown, "text/markdown;charset=utf-8");
    return;
  }
  if (version.table_data) {
    const { columns, rows } = version.table_data;
    const csv = [
      columns.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","),
      ...rows.map((r) =>
        r.map((cell) => `"${cell == null ? "" : String(cell).replace(/"/g, '""')}"`).join(","),
      ),
    ].join("\n");
    downloadFile(`${slug}_v${version.version}.csv`, csv, "text/csv;charset=utf-8");
    return;
  }
  if (version.figure || version.spec) {
    downloadFile(
      `${slug}_v${version.version}.json`,
      JSON.stringify({ spec: version.spec, figure: version.figure }, null, 2),
      "application/json;charset=utf-8",
    );
  }
}

export function ArtifactsPanel({
  artifacts,
  dark,
  onClose,
  onRequestEdit,
}: ArtifactsPanelProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedVersions, setSelectedVersions] = useState<Record<string, number>>({});
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    if (!fullscreen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [fullscreen]);

  const activeArtifact = useMemo(() => {
    if (artifacts.length === 0) return null;
    if (selectedId) {
      const found = artifacts.find((a) => a.id === selectedId);
      if (found) return found;
    }
    return artifacts[artifacts.length - 1];
  }, [artifacts, selectedId]);

  const activeVersion = useMemo(() => {
    if (!activeArtifact || activeArtifact.versions.length === 0) return null;
    const chosen = selectedVersions[activeArtifact.id];
    if (chosen != null) {
      const found = activeArtifact.versions.find((v) => v.version === chosen);
      if (found) return found;
    }
    return activeArtifact.versions[activeArtifact.versions.length - 1];
  }, [activeArtifact, selectedVersions]);

  const containerCls = fullscreen
    ? "fixed inset-3 sm:inset-6 z-50 flex flex-col overflow-hidden rounded-2xl border border-[var(--aae-border)] bg-[var(--aae-surface)] shadow-2xl"
    : "flex h-full min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-[var(--aae-border)] bg-[var(--aae-surface)]/95 backdrop-blur";

  return (
    <>
      {fullscreen && (
        <div
          aria-hidden="true"
          onClick={() => setFullscreen(false)}
          className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px]"
        />
      )}
      <aside className={containerCls} aria-label="Interactive Artifacts panel">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--aae-border)] px-4 py-3">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-[var(--aae-text)]">Artifacts</h2>
          <p className="text-[11px] text-[var(--aae-text-muted)]">
            {artifacts.length === 0
              ? "Verified dashboards, charts, SQL, and reports appear here"
              : `${artifacts.length} ${artifacts.length === 1 ? "item" : "items"}`}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setFullscreen((v) => !v)}
            className="rounded-lg border border-[var(--aae-border)] px-2 py-1 text-[11px] font-medium text-[var(--aae-text)] transition hover:bg-[var(--aae-accent-soft)]"
          >
            {fullscreen ? "Exit" : "Expand"}
          </button>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close artifacts panel"
              className="rounded-lg border border-[var(--aae-border)] px-2 py-1 text-[11px] font-medium text-[var(--aae-text-muted)] transition hover:text-[var(--aae-text)]"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {artifacts.length > 0 && (
        <div className="flex shrink-0 gap-1.5 overflow-x-auto border-b border-[var(--aae-border)]/70 px-3 py-2">
          {artifacts.map((art) => {
            const isSelected = activeArtifact?.id === art.id;
            return (
              <button
                key={art.id}
                type="button"
                onClick={() => setSelectedId(art.id)}
                className={`shrink-0 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                  isSelected
                    ? "border-[var(--aae-accent)] bg-[var(--aae-accent-soft)] text-[var(--aae-accent-strong)]"
                    : "border-[var(--aae-border)] bg-transparent text-[var(--aae-text-muted)] hover:text-[var(--aae-text)]"
                }`}
              >
                <span className="uppercase opacity-75">{art.kind}</span>
                <span className="mx-1">·</span>
                <span className="max-w-[140px] truncate">{art.title}</span>
                {art.current_version > 1 && (
                  <span className="ml-1 opacity-75">v{art.current_version}</span>
                )}
              </button>
            );
          })}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {!activeArtifact || !activeVersion ? (
          <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-[var(--aae-border)] p-4 text-center text-xs text-[var(--aae-text-muted)]">
            Ask a question in Fast or Deep Research mode to generate verified interactive artifacts.
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <h3 className="truncate text-sm font-semibold text-[var(--aae-text)]">
                  {activeArtifact.title}
                </h3>
                <p className="text-[11px] text-[var(--aae-text-muted)]">
                  Version {activeVersion.version} · {activeVersion.change_note}
                </p>
              </div>
              <div className="flex items-center gap-1.5">
                {activeArtifact.versions.length > 1 && (
                  <select
                    aria-label="Artifact version"
                    value={activeVersion.version}
                    onChange={(e) =>
                      setSelectedVersions((prev) => ({
                        ...prev,
                        [activeArtifact.id]: Number(e.target.value),
                      }))
                    }
                    className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-surface)] px-2 py-1 text-[11px] text-[var(--aae-text)]"
                  >
                    {activeArtifact.versions.map((v) => (
                      <option key={v.version} value={v.version}>
                        v{v.version}
                      </option>
                    ))}
                  </select>
                )}
                {onRequestEdit && (
                  <button
                    type="button"
                    onClick={() => onRequestEdit(activeArtifact)}
                    className="rounded-lg border border-[var(--aae-border)] px-2 py-1 text-[11px] font-medium text-[var(--aae-accent-strong)] hover:bg-[var(--aae-accent-soft)]"
                  >
                    Refine
                  </button>
                )}
                {!activeVersion.report && <button
                  type="button"
                  onClick={() => exportVersion(activeArtifact, activeVersion)}
                  className="rounded-lg border border-[var(--aae-border)] px-2 py-1 text-[11px] font-medium text-[var(--aae-text)] hover:bg-[var(--aae-accent-soft)]"
                >
                  Export
                </button>}
              </div>
            </div>

            {activeVersion.report && (
              <AnalyticalReportView report={activeVersion.report} dark={dark}
                expanded={fullscreen} historical={activeVersion.client_supplied === true} />
            )}

            {activeVersion.dashboard && (
              <DashboardView
                key={`${activeArtifact.id}:${activeVersion.version}`}
                dashboard={activeVersion.dashboard}
                dark={dark}
                expanded={fullscreen}
                verified={activeVersion.verified === true && !activeVersion.client_supplied}
              />
            )}

            {activeVersion.figure && (
              <PlotlyChart
                figure={activeVersion.figure}
                dark={dark}
                height={fullscreen ? 520 : 320}
              />
            )}

            {activeVersion.sql && (
              <pre className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)] p-3 font-mono text-xs text-[var(--aae-text)]">
                {activeVersion.sql}
              </pre>
            )}

            {activeVersion.table_data && (
              <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)]">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[var(--aae-bg)] text-[var(--aae-text-muted)]">
                    <tr>
                      {activeVersion.table_data.columns.map((col) => (
                        <th key={col} className="whitespace-nowrap px-3 py-2 font-medium">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--aae-border)]/70">
                    {activeVersion.table_data.rows.slice(0, 50).map((row, rIdx) => (
                      <tr key={rIdx}>
                        {row.map((cell, cIdx) => (
                          <td key={cIdx} className="whitespace-nowrap px-3 py-1.5 text-[var(--aae-text)]">
                            {cell == null ? "—" : String(cell)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {activeVersion.markdown && (
              <div className="whitespace-pre-wrap rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)]/60 p-3 text-xs leading-relaxed text-[var(--aae-text)]">
                {activeVersion.markdown}
              </div>
            )}

            {activeVersion.rationale && (
              <p className="text-[11px] text-[var(--aae-text-muted)]">
                <span className="font-semibold">Rationale: </span>
                {activeVersion.rationale}
              </p>
            )}
          </div>
        )}
      </div>
    </aside>
    </>
  );
}
