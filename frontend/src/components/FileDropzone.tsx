import { useRef, useState } from "react";
import { FileSpreadsheet, UploadCloud, X } from "lucide-react";

interface FileDropzoneProps {
  file: File | null;
  sheet: string;
  onFileChange: (file: File | null) => void;
  onSheetChange: (sheet: string) => void;
}

export function FileDropzone({
  file,
  sheet,
  onFileChange,
  onSheetChange,
}: FileDropzoneProps) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const acceptFile = (candidate: File | undefined) => {
    if (!candidate) return;
    const lower = candidate.name.toLowerCase();
    if (lower.endsWith(".csv") || lower.endsWith(".xlsx")) {
      onFileChange(candidate);
    }
  };

  return (
    <div className={`aae-glass aae-dataset rounded-xl border border-[var(--aae-border)] p-3 ${file ? "" : "aae-dataset-empty"}`}>
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            acceptFile(e.dataTransfer.files[0]);
          }}
          aria-label={file ? "Replace dataset" : "Upload dataset"}
          className={`flex flex-1 cursor-pointer items-center gap-3 rounded-lg border-2 border-dashed px-4 py-3 transition ${
            dragging
              ? "border-[var(--aae-accent)] bg-[var(--aae-surface-muted)]"
              : "border-[var(--aae-border)] hover:border-[var(--aae-accent)]"
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".csv,.xlsx"
            className="hidden"
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => {
              acceptFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          {file ? (
            <>
              <FileSpreadsheet className="h-6 w-6 shrink-0 text-[var(--aae-accent)]" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{file.name}</p>
                <p className="text-xs text-[var(--aae-text-muted)]">
                  {(file.size / 1024).toFixed(1)} KB — click or drop to replace
                </p>
              </div>
              <button
                type="button"
                aria-label="Clear selected file"
                onClick={(e) => {
                  e.stopPropagation();
                  onFileChange(null);
                }}
                className="rounded-md p-1 text-[var(--aae-text-muted)] hover:bg-[var(--aae-surface-muted)] hover:text-[var(--aae-text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </>
          ) : (
            <>
              <UploadCloud className="h-6 w-6 shrink-0 text-[var(--aae-accent)]" />
              <div>
                <p className="text-sm font-medium">
                  Drop a CSV or Excel (.xlsx) file here, or click to browse
                </p>
                <p className="text-xs text-[var(--aae-text-muted)]">
                  CSV and XLSX · processed by your configured AAE server
                </p>
              </div>
            </>
          )}
        </div>

        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)] lg:w-48">
          Excel sheet (optional)
          <input
            type="text"
            value={sheet}
            onChange={(e) => onSheetChange(e.target.value)}
            placeholder="e.g. Sheet1"
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
          />
        </label>
      </div>
    </div>
  );
}

