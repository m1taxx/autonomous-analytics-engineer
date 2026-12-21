import { useState } from "react";
import { PlotlyChart } from "./PlotlyChart";
import type { DashboardData, DashboardTile } from "../types/api";

function TileSource({ tile }: { tile: DashboardTile }) {
  return (
    <details className="border-t border-[var(--aae-border)]/70 px-3 py-2 text-[11px] text-[var(--aae-text-muted)]">
      <summary className="cursor-pointer">
        {tile.data_ref}
        {tile.snapshot_rows != null && ` · ${tile.snapshot_rows} snapshot rows`}
        {" · Source & evidence"}
      </summary>
      <div className="mt-2 break-all space-y-1">
        <p>Step: {tile.source_step_id}</p>
        {tile.conditions && <p>Conditions: {tile.conditions}</p>}
        {tile.evidence_ids.map((id) => <p key={id} className="font-mono">{id}</p>)}
      </div>
    </details>
  );
}

function TableTile({ tile }: { tile: DashboardTile }) {
  const [search, setSearch] = useState("");
  const table = tile.table_data;
  if (!table) return null;
  const query = search.trim().toLocaleLowerCase();
  const rows = table.rows.filter((row) =>
    !query || row.some((cell) => String(cell ?? "").toLocaleLowerCase().includes(query))
  );
  return (
    <div className="p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{tile.title}</h3>
        <input
          type="search"
          aria-label="Filter displayed table rows"
          placeholder="Filter rows..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="min-w-0 max-w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-2 py-1.5 text-xs"
        />
      </div>
      <p className="my-2 text-[11px] text-[var(--aae-text-muted)]">
        {rows.length} of {table.rows.length} displayed snapshot rows
        {table.truncated && " · bounded preview"}
      </p>
      <div className="max-h-72 overflow-auto rounded-lg border border-[var(--aae-border)]">
        <table className="w-full text-left text-xs">
          <thead className="sticky top-0 bg-[var(--aae-bg)] text-[var(--aae-text-muted)]">
            <tr>{table.columns.map((col) => (
              <th scope="col" className="px-3 py-2 font-medium" key={col}>{col}</th>
            ))}</tr>
          </thead>
          <tbody className="divide-y divide-[var(--aae-border)]/70">
            {rows.map((row, i) => (
              <tr key={i}>{row.map((cell, j) => (
                <td key={j} className="whitespace-nowrap px-3 py-1.5">
                  {cell == null ? "—" : String(cell)}
                </td>
              ))}</tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="p-3 text-xs">No matching rows.</p>}
      </div>
    </div>
  );
}

export function DashboardView({
  dashboard, dark, expanded, verified,
}: {
  dashboard: DashboardData;
  dark: boolean;
  expanded: boolean;
  verified: boolean;
}) {
  return (
    <div className="space-y-3 text-[var(--aae-text)]" aria-label="Analytical dashboard">
      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs">
        <span className="text-[var(--aae-text-muted)]">{dashboard.dataset || "Dataset"} · Analysis snapshot</span>
        <span className={verified ? "text-emerald-600 dark:text-emerald-300" : "text-amber-600 dark:text-amber-300"}>
          {verified ? "Data provenance verified" : "Historical version · not revalidated"}
        </span>
      </div>
      <div className={`grid grid-cols-1 gap-3 ${expanded ? "md:grid-cols-2" : ""}`}>
        {dashboard.tiles.map((tile) => (
          <section
            key={tile.id}
            aria-label={tile.title}
            className={`min-w-0 overflow-hidden rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)]/40 ${expanded && tile.span === 2 ? "md:col-span-2" : ""}`}
          >
            {tile.kind === "metric" && (
              <div className="p-4">
                <p className="break-words text-xs font-medium text-[var(--aae-text-muted)]">
                  {tile.metric || tile.title}{tile.group && ` · ${tile.group}`}
                </p>
                <p className="mt-2 break-words text-3xl font-semibold tabular-nums text-[var(--aae-text)]">
                  {tile.display}
                </p>
              </div>
            )}
            {tile.kind === "chart" && tile.figure && (
              <PlotlyChart figure={tile.figure} dark={dark} height={expanded ? 380 : 300} />
            )}
            {tile.kind === "table" && <TableTile tile={tile} />}
            <TileSource tile={tile} />
          </section>
        ))}
      </div>
    </div>
  );
}
