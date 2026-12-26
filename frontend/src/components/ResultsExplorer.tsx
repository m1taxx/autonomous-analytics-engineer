import { useMemo, useState } from "react";
import type { ArtifactTableData, PlotlyFigure } from "../types/api";
import { PlotlyChart } from "./PlotlyChart";

type Cell = ArtifactTableData["rows"][number][number];
type Sort = { column: number; direction: 1 | -1 };

export function SnapshotTable({ table, title }: { table: ArtifactTableData; title: string }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<Sort | null>(null);
  const [page, setPage] = useState(0);
  const size = 20;
  const rows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const result = table.rows.filter(row => !query || row.some(cell =>
      String(cell ?? "").toLocaleLowerCase().includes(query)));
    if (!sort) return result;
    const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
    return result.sort((a, b) => {
      const x = a[sort.column], y = b[sort.column];
      if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
      return sort.direction * (typeof x === "number" && typeof y === "number"
        ? x - y : collator.compare(String(x), String(y)));
    });
  }, [table, search, sort]);
  const last = Math.max(0, Math.ceil(rows.length / size) - 1);
  const current = Math.min(page, last);
  const button = "rounded-lg border border-[var(--aae-border)] px-3 py-2 hover:bg-[var(--aae-accent-soft)] disabled:opacity-40";
  return (
    <div className="min-w-0 space-y-2 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="break-words text-sm font-semibold">{title}</h3>
        <input type="search" aria-label="Filter displayed table rows" placeholder="Filter rows…"
          className="min-w-0 max-w-full rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2"
          value={search} onChange={e => { setSearch(e.target.value); setPage(0); }} />
      </div>
      <p role="status" className="text-[var(--aae-text-muted)]">
        {rows.length} of {table.rows.length} displayed snapshot rows
        {(table.truncated || table.row_count > table.rows.length) && " · bounded preview"}
      </p>
      <div className="max-h-80 overflow-auto rounded-lg border border-[var(--aae-border)]">
        <table aria-label={title} className="w-full text-left tabular-nums">
          <thead className="sticky top-0 bg-[var(--aae-bg)] text-[var(--aae-text-muted)]">
            <tr>{table.columns.map((col, i) => (
              <th key={i} scope="col" aria-sort={sort?.column !== i ? "none" :
                sort.direction === 1 ? "ascending" : "descending"}>
                <button type="button" className="w-full whitespace-nowrap px-3 py-2.5 text-left font-medium hover:text-[var(--aae-accent-strong)]"
                  onClick={() => {
                    setPage(0);
                    setSort(prev => prev?.column !== i ? { column: i, direction: 1 }
                      : prev.direction === 1 ? { column: i, direction: -1 } : null);
                  }}>
                  {col} <span aria-hidden="true">{sort?.column !== i ? "↕" : sort.direction === 1 ? "↑" : "↓"}</span>
                </button>
              </th>
            ))}</tr>
          </thead>
          <tbody className="divide-y divide-[var(--aae-border)]/60">
            {rows.slice(current * size, (current + 1) * size).map((row, i) => (
              <tr key={i} className="hover:bg-[var(--aae-accent-soft)]">
                {row.map((cell, j) => <td key={j}
                  className={"whitespace-nowrap px-3 py-2 " + (typeof cell === "number" ? "text-right" : "")}>
                  {cell == null ? "—" : String(cell)}
                </td>)}
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="p-3">No matching rows.</p>}
      </div>
      {last > 0 && <div className="flex flex-wrap items-center justify-end gap-2">
        <button type="button" className={button} disabled={!current} onClick={() => setPage(current - 1)}>Previous</button>
        <span>{current + 1} / {last + 1}</span>
        <button type="button" className={button} disabled={current === last} onClick={() => setPage(current + 1)}>Next</button>
      </div>}
    </div>
  );
}

function scalar(value: unknown): value is Cell {
  return value === null || typeof value === "string" || typeof value === "boolean"
    || (typeof value === "number" && Number.isFinite(value));
}

function points(figure: PlotlyFigure): ArtifactTableData | null {
  const rows: Cell[][] = [];
  for (const [index, trace] of figure.data.entries()) {
    const { x, y, type, name } = trace;
    if (!["bar", "scatter", "scattergl"].includes(String(type ?? "scatter"))
      || !Array.isArray(x) || !Array.isArray(y) || x.length !== y.length
      || !x.every(scalar) || !y.every(scalar)) return null;
    const series = typeof name === "string" && name.trim() ? name : `Series ${index + 1}`;
    for (let i = 0; i < x.length; i++) rows.push([series, x[i], y[i]]);
  }
  return rows.length ? { columns: ["Series", "X", "Y"], rows, row_count: rows.length } : null;
}

export function ChartExplorer({ figure, title, subtitle, dark, height }: {
  figure: PlotlyFigure; title?: string; subtitle?: string; dark: boolean; height: number;
}) {
  const [showData, setShowData] = useState(false);
  const [reset, setReset] = useState(0);
  const table = useMemo(() => points(figure), [figure]);
  const plot = useMemo(() => {
    if (!title || !figure.layout) return figure;
    const heading = figure.layout.title;
    const text = typeof heading === "string" ? heading : (heading as { text?: string } | null)?.text;
    return text === title || (subtitle && text === `${title}<br><sup>${subtitle}</sup>`) ? { ...figure, layout: { ...figure.layout, title: undefined } } : figure;
  }, [figure, title, subtitle]);
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2 px-3 pt-3">
        {title && <h3 className="min-w-0 flex-1 basis-36 break-words text-sm font-semibold">{title}</h3>}
        <div className="ml-auto flex flex-wrap items-center gap-1 text-xs">
          {table && ["Chart", "Data"].map((label, i) => (
            <button type="button" key={label} aria-pressed={showData === Boolean(i)}
              onClick={() => setShowData(Boolean(i))}
              className="rounded-lg px-3 py-2 text-[var(--aae-text-muted)] aria-pressed:bg-[var(--aae-accent-soft)] aria-pressed:text-[var(--aae-accent-strong)]">
              {label}
            </button>
          ))}
          {!showData && <button type="button" onClick={() => setReset(n => n + 1)}
            className="rounded-lg border border-[var(--aae-border)] px-3 py-2 hover:bg-[var(--aae-accent-soft)]">
            Reset view
          </button>}
        </div>
      </div>
      {subtitle && <p className="px-3 pt-1 text-xs text-[var(--aae-text-muted)]">{subtitle}</p>}
      {showData && table ? <SnapshotTable table={table} title="Chart coordinates" />
        : <PlotlyChart key={reset} figure={plot} dark={dark} height={height} />}
    </div>
  );
}
