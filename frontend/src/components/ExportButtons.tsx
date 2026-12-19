import { Download, FileJson } from "lucide-react";
import { downloadTextFile, exportJsonReport } from "../utils/export";

interface ExportButtonsProps {
  baseName: string;
  data: unknown;
  markdown: string;
}

export function ExportButtons({ baseName, data, markdown }: ExportButtonsProps) {
  return (
    <div className="flex flex-wrap gap-2">
      <button
        type="button"
        onClick={() => exportJsonReport(`${baseName}.json`, data)}
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium hover:border-[var(--aae-accent)]"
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
        className="aae-glass inline-flex items-center gap-1.5 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-surface)] px-3 py-1.5 text-xs font-medium hover:border-[var(--aae-accent)]"
      >
        <Download className="h-3.5 w-3.5 text-[var(--aae-accent)]" />
        Export Markdown
      </button>
    </div>
  );
}

