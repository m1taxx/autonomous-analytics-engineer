import { useEffect, useState, type ReactNode } from "react";
import { Database, Play } from "lucide-react";
import { fetchSqlDatabases, runSqlQuery } from "../api/client";
import { ExportButtons } from "../components/ExportButtons";
import { KpiCard } from "../components/KpiCard";
import { ErrorBanner, LoadingBanner } from "../components/StatusBanner";
import type { SqlDatabaseItem, SqlQueryResponse } from "../types/api";

const SQL_KEYWORDS = new Set([
  "SELECT",
  "FROM",
  "WHERE",
  "GROUP",
  "BY",
  "ORDER",
  "LIMIT",
  "OFFSET",
  "AS",
  "AND",
  "OR",
  "NOT",
  "IN",
  "IS",
  "NULL",
  "JOIN",
  "LEFT",
  "RIGHT",
  "INNER",
  "OUTER",
  "ON",
  "CASE",
  "WHEN",
  "THEN",
  "ELSE",
  "END",
  "DISTINCT",
  "HAVING",
  "UNION",
  "ALL",
  "WITH",
  "COUNT",
  "SUM",
  "AVG",
  "MIN",
  "MAX",
  "ASC",
  "DESC",
  "LIKE",
  "BETWEEN",
]);

function highlightSql(code: string): ReactNode[] {
  const tokenRegex = /(--[^\n]*|'[^']*'|\b[A-Za-z_][A-Za-z0-9_]*\b|\b\d+(?:\.\d+)?\b)/g;
  const parts: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = tokenRegex.exec(code)) !== null) {
    if (match.index > lastIndex) {
      parts.push(code.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("--")) {
      parts.push(
        <span key={match.index} className="text-slate-400 dark:text-slate-500">
          {token}
        </span>,
      );
    } else if (token.startsWith("'")) {
      parts.push(
        <span key={match.index} className="text-emerald-600 dark:text-emerald-400">
          {token}
        </span>,
      );
    } else if (/^\d/.test(token)) {
      parts.push(
        <span key={match.index} className="text-amber-600 dark:text-amber-400">
          {token}
        </span>,
      );
    } else if (SQL_KEYWORDS.has(token.toUpperCase())) {
      parts.push(
        <span
          key={match.index}
          className="font-semibold text-sky-600 dark:text-sky-400"
        >
          {token}
        </span>,
      );
    } else {
      parts.push(token);
    }
    lastIndex = tokenRegex.lastIndex;
  }

  if (lastIndex < code.length) {
    parts.push(code.slice(lastIndex));
  }
  return parts;
}

function sqlResultToMarkdown(res: SqlQueryResponse): string {
  const header = `| ${res.columns.join(" | ")} |`;
  const sep = `| ${res.columns.map(() => "---").join(" | ")} |`;
  const rows = res.rows.map(
    (row) => `| ${row.map((cell) => (cell === null ? "—" : String(cell))).join(" | ")} |`,
  );
  return [`# SQL Query Result (${res.row_count} rows)`, "", header, sep, ...rows, ""].join(
    "\n",
  );
}

export function SqlEditorView() {
  const [databases, setDatabases] = useState<SqlDatabaseItem[]>([]);
  const [selectedAlias, setSelectedAlias] = useState("");
  const [query, setQuery] = useState(
    "-- Read-only SQLite query against a server-allowlisted database\nSELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name LIMIT 50;",
  );
  const [maxRows, setMaxRows] = useState(100);
  const [loadingDbs, setLoadingDbs] = useState(true);
  const [loadingQuery, setLoadingQuery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SqlQueryResponse | null>(null);

  useEffect(() => {
    let active = true;
    setLoadingDbs(true);
    void fetchSqlDatabases()
      .then((res) => {
        if (!active) return;
        setDatabases(res.databases);
        if (res.databases.length > 0) {
          setSelectedAlias(res.databases[0].alias);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (active) setLoadingDbs(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleRun = async () => {
    if (!selectedAlias || !query.trim()) return;
    setLoadingQuery(true);
    setError(null);
    try {
      setResult(await runSqlQuery(selectedAlias, query, maxRows));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingQuery(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="aae-page-title">Read-Only SQL Editor</h2>
          <p className="text-sm text-[var(--aae-text-muted)]">
            Execute SELECT queries strictly against server-allowlisted SQLite aliases
          </p>
        </div>
        <div className="flex items-center gap-2">
          {result ? (
            <ExportButtons
              baseName="aae-sql-result"
              data={result}
              markdown={sqlResultToMarkdown(result)}
            />
          ) : null}
          <button
            type="button"
            disabled={!selectedAlias || !query.trim() || loadingQuery}
            onClick={() => void handleRun()}
            className="aae-glass-action inline-flex items-center gap-2 rounded-lg bg-[var(--aae-accent)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--aae-accent-hover)] disabled:cursor-not-allowed disabled:opacity-50 dark:text-slate-950"
          >
            <Play className="h-4 w-4" />
            Run Query
          </button>
        </div>
      </div>

      {!loadingDbs && databases.length === 0 ? (
        <div className="flex items-start gap-3 rounded-xl border border-dashed border-[var(--aae-border)] bg-[var(--aae-surface)] p-4 text-sm text-[var(--aae-text-muted)]">
          <Database className="mt-0.5 h-5 w-5 shrink-0 text-[var(--aae-accent)]" />
          <div>
            <p className="font-medium text-[var(--aae-text)]">
              No allowlisted databases configured
            </p>
            <p className="mt-1 text-xs">
              Set the server environment variable{" "}
              <code className="rounded bg-[var(--aae-surface-muted)] px-1.5 py-0.5 font-mono">
                AAE_ALLOWED_DBS=demo=/path/to/data.db
              </code>{" "}
              and restart the API to enable read-only SQL access.
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
          Database alias
          <select
            value={selectedAlias}
            onChange={(e) => setSelectedAlias(e.target.value)}
            disabled={databases.length === 0}
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)] disabled:opacity-50"
          >
            {databases.length === 0 ? (
              <option value="">No databases available</option>
            ) : (
              databases.map((db) => (
                <option key={db.alias} value={db.alias}>
                  {db.alias}
                </option>
              ))
            )}
          </select>
        </label>

        <label className="flex flex-col gap-1 text-xs text-[var(--aae-text-muted)]">
          Max rows (1–500)
          <input
            type="number"
            min={1}
            max={500}
            value={maxRows}
            onChange={(e) => {
              const parsed = Number(e.target.value);
              if (Number.isFinite(parsed)) {
                setMaxRows(Math.min(500, Math.max(1, Math.trunc(parsed))));
              }
            }}
            className="rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-2 text-sm text-[var(--aae-text)] outline-none focus:border-[var(--aae-accent)]"
          />
        </label>
      </div>

      <div className="rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4">
        <span className="text-xs font-medium uppercase tracking-wide text-[var(--aae-text-muted)]">
          SQL Query
        </span>
        <div className="relative mt-2 min-h-[150px] overflow-hidden rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)]">
          <pre
            aria-hidden="true"
            className="pointer-events-none whitespace-pre-wrap break-words p-3 font-mono text-xs leading-5"
          >
            {highlightSql(query)}
            {"\n"}
          </pre>
          <textarea
            aria-label="SQL query editor"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            spellCheck={false}
            rows={6}
            className="absolute inset-0 h-full w-full resize-none bg-transparent p-3 font-mono text-xs leading-5 text-transparent caret-[var(--aae-text)] outline-none"
          />
        </div>
      </div>

      {loadingQuery ? <LoadingBanner label="Executing read-only SQL query..." /> : null}
      {error ? <ErrorBanner message={error} /> : null}

      {result ? (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Rows Returned" value={result.row_count} />
            <KpiCard label="Columns" value={result.columns.length} />
            <KpiCard label="Elapsed" value={`${result.elapsed_ms.toFixed(1)} ms`} />
            <KpiCard
              label="Truncated"
              value={result.truncated ? "Yes" : "No"}
              tone={result.truncated ? "warn" : "good"}
            />
          </div>

          <div className="overflow-x-auto rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)]">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--aae-border)] bg-[var(--aae-surface-muted)] text-xs uppercase text-[var(--aae-text-muted)]">
                <tr>
                  {result.columns.map((col) => (
                    <th key={col} className="px-4 py-2.5 font-mono">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--aae-border)]">
                {result.rows.map((row, rowIdx) => (
                  <tr key={rowIdx} className="hover:bg-[var(--aae-surface-muted)]/60">
                    {row.map((cell, colIdx) => (
                      <td
                        key={`${rowIdx}-${colIdx}`}
                        className="px-4 py-2 font-mono text-xs"
                      >
                        {cell === null ? "—" : String(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  );
}

