import { useState } from "react";
import { DashboardView } from "./DashboardView";
import { loadPlotly } from "./loadPlotly";
import type { AnalyticalReport, DashboardTile, PlotlyFigure } from "../types/api";

const escapeHtml = (value: unknown): string =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c] ?? c));

const hypothesisStatus = (status: string) =>
  status === "criterion_met" ? "Criterion met" : "Criterion not met";

function chartData(tile: DashboardTile): string {
  return (tile.figure?.data ?? []).map((trace) =>
    "<pre>" + escapeHtml(JSON.stringify(trace, null, 2)) + "</pre>"
  ).join("");
}

async function chartImage(figure: PlotlyFigure): Promise<string | null> {
  try {
    const library = await loadPlotly();
    const plotly = library as unknown as {
      toImage: (figure: PlotlyFigure, options: Record<string, unknown>) => Promise<string>;
    };
    const image = await plotly.toImage({
      data: figure.data,
      layout: {
        ...figure.layout, paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff",
        font: { color: "#202025" }, autosize: false,
      },
    }, { format: "png", width: 940, height: 500 });
    return /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(image) ? image : null;
  } catch {
    return null;
  }
}

export async function reportHtml(report: AnalyticalReport, historical = false): Promise<string> {
  const visuals = await Promise.all((report.visuals?.tiles ?? []).map(async (tile) => {
    let content = "";
    if (tile.figure) {
      const image = await chartImage(tile.figure);
      content = image
        ? '<img alt="' + escapeHtml(tile.title) + '" src="' + image + '">'
        : "<p>Chart image unavailable; source trace data:</p>" + chartData(tile);
    } else if (tile.table_data) {
      const table = tile.table_data;
      content = "<table><thead><tr>" + table.columns.map(c => "<th>" + escapeHtml(c) + "</th>").join("")
        + "</tr></thead><tbody>" + table.rows.map(row => "<tr>"
          + row.map(c => "<td>" + escapeHtml(c) + "</td>").join("") + "</tr>").join("")
        + "</tbody></table><p>" + escapeHtml(table.truncated ? "Bounded preview" : "Snapshot rows") + "</p>";
    } else {
      content = "<strong>" + escapeHtml(tile.display) + "</strong>";
    }
    return "<section><h3>" + escapeHtml(tile.title) + "</h3>" + content
      + "<small>Source: " + escapeHtml(tile.source_step_id) + " · "
      + escapeHtml(tile.evidence_ids.join(", ")) + "</small></section>";
  }));
  const sections = report.sections.map(section =>
    "<section><h2>" + escapeHtml(section.heading) + "</h2>"
    + "<small>AI-selected section · " + escapeHtml(section.kind) + "</small>"
    + section.evidence.map(ref =>
      "<p><strong>" + escapeHtml(ref.label) + ": " + escapeHtml(ref.display)
      + "</strong><br><small>" + escapeHtml([ref.id, ref.source_step_id, ref.conditions].filter(Boolean).join(" · "))
      + "</small></p>").join("")
    + (section.commentary ? "<p><em>AI interpretation — not independently verified:</em> "
      + escapeHtml(section.commentary) + "</p>" : "") + "</section>",
  ).join("");
  const hypotheses = (report.checked_hypotheses ?? []).map(h =>
    "<p>" + escapeHtml(h.text) + " — " + escapeHtml(hypothesisStatus(h.status))
    + "<br><small>" + escapeHtml(h.evidence_ids.join(", ")) + "</small></p>",
  ).join("");
  return '<!doctype html><html><head><meta charset="utf-8"><title>'
    + escapeHtml(report.title) + '</title><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">'
    + "<style>body{font:15px system-ui;color:#222;max-width:940px;margin:36px auto;padding:0 24px}h1{font-size:32px}h2{font-size:21px}section{border-top:1px solid #ddd;padding:16px 0;break-inside:avoid}small{color:#555;overflow-wrap:anywhere}img{max-width:100%}table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #ddd;padding:7px;text-align:left;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:10px}@media print{body{margin:0;padding:0}section{break-inside:auto}img,tr{break-inside:avoid}}</style>"
    + "</head><body><h1>" + escapeHtml(report.title) + "</h1><p>Dataset: "
    + escapeHtml(report.dataset) + " · Execution: " + escapeHtml(report.execution_id) + "</p><p>"
    + (historical ? "Historical snapshot; not revalidated." : "Evidence-backed values; AI headings and interpretation are not independently verified.")
    + "</p>" + sections
    + (hypotheses ? "<section><h2>Checked criteria</h2><p>Exploratory descriptive comparisons, not causality or statistical significance.</p>" + hypotheses + "</section>" : "")
    + visuals.join("") + "</body></html>";
}

export function AnalyticalReportView({ report, dark, expanded, historical = false }: {
  report: AnalyticalReport; dark: boolean; expanded: boolean; historical?: boolean;
}) {
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  async function exportReport(print: boolean) {
    setExporting(true);
    setError("");
    try {
      const html = await reportHtml(report, historical);
      if (print) {
        const frame = document.createElement("iframe");
        frame.title = "Printable analytical report";
        frame.style.cssText = "position:fixed;width:1px;height:1px;opacity:0;pointer-events:none";
        frame.setAttribute("sandbox", "allow-same-origin allow-modals");
        frame.onload = () => {
          try {
            const win = frame.contentWindow;
            if (!win) throw new Error("Print window unavailable");
            win.addEventListener("afterprint", () => frame.remove(), { once: true });
            win.focus();
            win.print();
          } catch {
            frame.remove();
            setError("Printing is unavailable. Download HTML and print it instead.");
          }
        };
        frame.srcdoc = html;
        document.body.appendChild(frame);
      } else {
        const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "analytical-report.html";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch {
      setError("Report export failed.");
    } finally {
      setExporting(false);
    }
  }
  return <article className="space-y-4">
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <button type="button" disabled={exporting} onClick={() => void exportReport(false)}
        className="rounded-lg border border-[var(--aae-border)] px-3 py-2">Download HTML</button>
      <button type="button" disabled={exporting} onClick={() => void exportReport(true)}
        className="rounded-lg border border-[var(--aae-border)] px-3 py-2">Print / Save PDF</button>
      {exporting && <span role="status">Preparing report…</span>}
      {error && <p role="alert">{error}</p>}
    </div>
    <p className="text-xs text-[var(--aae-text-muted)]">
      {historical ? "Historical snapshot; not revalidated." : "Evidence-backed values. AI headings and interpretations are not independently verified."}
    </p>
    {report.sections.map((section, idx) => <section key={idx}
      className="space-y-3 rounded-xl border border-[var(--aae-border)] p-4">
      <h3 className="text-base font-semibold">{section.heading}</h3>
      {section.evidence.map(ref => <div key={ref.id} className="border-b border-[var(--aae-border)] pb-2">
        <p className="text-xs">{ref.label}</p>
        <p className="text-lg font-semibold tabular-nums">{ref.display}</p>
        <details className="text-[11px] text-[var(--aae-text-muted)]">
          <summary>Source & evidence</summary>
          <p className="break-all">{ref.id} · {ref.source_step_id}</p>
          {ref.conditions && <p>{ref.conditions}</p>}
        </details>
      </div>)}
      {section.commentary && <p className="whitespace-pre-wrap text-sm leading-relaxed">
        <span className="block text-xs text-[var(--aae-text-muted)]">AI interpretation — not independently verified</span>
        {section.commentary}
      </p>}
    </section>)}
    {!!report.checked_hypotheses?.length && <section className="space-y-2">
      <h3 className="font-semibold">Checked criteria</h3>
      <p className="text-xs text-[var(--aae-text-muted)]">Exploratory descriptive comparisons, not causal or statistical proof.</p>
      {report.checked_hypotheses.map((h, idx) => <p key={idx} className="text-sm">
        {h.text} — {hypothesisStatus(h.status)} ({h.evidence_ids.join(", ")})
      </p>)}
    </section>}
    {report.visuals && <DashboardView dashboard={report.visuals} dark={dark}
      expanded={expanded} verified={!historical} />}
  </article>;
}
