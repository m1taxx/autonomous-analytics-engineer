import { ChartExplorer, SnapshotTable } from "./ResultsExplorer";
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

export function DashboardView({
  dashboard, dark, expanded, verified,
}: {
  dashboard: DashboardData;
  dark: boolean;
  expanded: boolean;
  verified: boolean;
}) {
  return (
    <div className="@container space-y-3 text-[var(--aae-text)]" aria-label="Analytical dashboard">
      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs">
        <span className="text-[var(--aae-text-muted)]">{dashboard.dataset || "Dataset"} · Analysis snapshot</span>
        <span className={verified ? "text-emerald-600 dark:text-emerald-300" : "text-amber-600 dark:text-amber-300"}>
          {verified ? "Data provenance verified" : "Historical version · not revalidated"}
        </span>
      </div>
      <div className={`grid grid-cols-1 gap-3 ${expanded ? "@[640px]:grid-cols-2" : ""}`}>
        {dashboard.tiles.map((tile) => (
          <section
            key={tile.id}
            aria-label={tile.title}
            className={`min-w-0 overflow-hidden rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)]/40 ${expanded && tile.span === 2 ? "@[640px]:col-span-2" : ""}`}
          >
            {tile.kind === "metric" && (
              <div className="border-l-2 border-[var(--aae-accent)] bg-gradient-to-r from-[var(--aae-accent-soft)] to-transparent p-4">
                <p className="break-words text-xs font-medium text-[var(--aae-text-muted)]">
                  {tile.metric || tile.title}{tile.group && ` · ${tile.group}`}
                </p>
                <p className="mt-2 break-words text-[clamp(1.45rem,3vw,2.15rem)] font-semibold tracking-tight tabular-nums text-[var(--aae-text)]">
                  {tile.display}
                </p>
              </div>
            )}
            {tile.kind === "chart" && tile.figure && (
              <ChartExplorer title={tile.title} subtitle={tile.chart_spec?.subtitle} figure={tile.figure} dark={dark} height={expanded ? 380 : 300} />
            )}
            {tile.kind === "table" && tile.table_data && <SnapshotTable table={tile.table_data} title={tile.title} />}
            <TileSource tile={tile} />
          </section>
        ))}
      </div>
    </div>
  );
}
