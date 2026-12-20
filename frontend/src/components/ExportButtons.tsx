import { useEffect, useState } from "react";
import { Copy, Download, FileJson, Printer } from "lucide-react";
import { downloadTextFile, exportJsonReport, exportPdfReport } from "../utils/export";

interface ExportButtonsProps {
  baseName: string;
  data: unknown;
  markdown: string;
}

export function ExportButtons({ baseName, data, markdown }: ExportButtonsProps) {
  const [copyStatus, setCopyStatus] = useState<"idle" | "copying" | "copied" | "error">("idle");

  useEffect(() => {
    if (copyStatus !== "copied" && copyStatus !== "error") return;
    const timer = window.setTimeout(
      () => setCopyStatus("idle"),
      copyStatus === "copied" ? 2000 : 4000,
    );
    return () => window.clearTimeout(timer);
  }, [copyStatus]);

  async function copyMarkdown() {
    setCopyStatus("copying");
    try {
      await navigator.clipboard.writeText(markdown);
      setCopyStatus("copied");
    } catch {
      setCopyStatus("error");
    }
  }

  return (
    <div className="aae-no-print flex flex-wrap gap-2">
      <button
        type="button"
        onClick={() => exportJsonReport(`${baseName}.json`, data)}
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium"
      >
        <FileJson className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
        Export JSON
      </button>
      <button
        type="button"
        onClick={() =>
          downloadTextFile(
            `${baseName}.md`,
            markdown,
            "text/markdown;charset=utf-8",
          )
        }
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium"
      >
        <Download className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
        Export Markdown
      </button>
      <button
        type="button"
        onClick={() => exportPdfReport(baseName, markdown)}
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium"
      >
        <Printer className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
        Export PDF
      </button>
      <button
        type="button"
        onClick={() => void copyMarkdown()}
        disabled={copyStatus === "copying"}
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium disabled:opacity-50"
      >
        <Copy className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
        Copy Markdown
      </button>
      <span aria-live="polite" className="self-center text-xs">
        {copyStatus === "copied" ? "Copied" : copyStatus === "error" ? "Copy failed. Use Export Markdown." : ""}
      </span>
    </div>
  );
}

