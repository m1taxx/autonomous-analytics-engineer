import { useEffect, useState } from "react";

type Kind = "fields" | "metrics" | "joins";
type Definition = Record<string, string>;

interface KnowledgeEntry {
  id: string;
  kind: Kind;
  definition: Definition;
  status: "user_confirmed_definition";
}

interface Candidate {
  kind: Kind;
  definition: Definition;
  checks: string[];
}

const allowed: Record<Kind, string[]> = {
  fields: ["table", "column", "role", "meaning"],
  metrics: ["name", "table", "column", "aggregation", "denominator", "grain"],
  joins: ["left_table", "left_column", "right_table", "right_column", "cardinality"],
};

export function knowledgeCandidates(preview: unknown): Candidate[] {
  if (!preview || typeof preview !== "object") return [];
  const catalog = preview as Record<string, unknown>;
  const candidates: Candidate[] = [];
  for (const kind of Object.keys(allowed) as Kind[]) {
    const entries = catalog[kind];
    if (!Array.isArray(entries)) continue;
    for (const entry of entries.slice(0, 8)) {
      if (!entry || entry.status !== "proposed_unverified") continue;
      const definition: Definition = {};
      for (const key of allowed[kind]) {
        if (typeof entry[key] === "string") definition[key] = entry[key];
      }
      if (Object.keys(definition).length) candidates.push({
        kind, definition,
        checks: Array.isArray(entry.checks)
          ? entry.checks.filter((x: unknown): x is string => typeof x === "string") : [],
      });
    }
  }
  return candidates;
}

function label(kind: Kind, d: Definition): string {
  if (kind === "fields") return `${d.table}.${d.column}`;
  if (kind === "metrics") return d.name;
  return `${d.left_table}.${d.left_column} → ${d.right_table}.${d.right_column}`;
}

function description(kind: Kind, d: Definition): string {
  if (kind === "fields") return `${d.role} · ${d.meaning}`;
  if (kind === "metrics") return `${d.aggregation}(${d.table}.${d.column})${d.denominator ? " / " + d.denominator : ""} · grain: ${d.grain}`;
  return `Proposed relationship: ${d.cardinality}`;
}

export function BusinessKnowledgePanel({ conversationId, scope, preview, disabled }: {
  conversationId: string; scope: string; preview: unknown; disabled: boolean;
}) {
  const [entries, setEntries] = useState<KnowledgeEntry[]>([]);
  const [durable, setDurable] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = `/api/v1/agent/knowledge/${encodeURIComponent(conversationId)}/${encodeURIComponent(scope)}`;

  useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    fetch(path, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load business knowledge.");
        const data = await response.json() as { entries: KnowledgeEntry[]; durable: boolean };
        if (!controller.signal.aborted) {
          setEntries(data.entries);
          setDurable(data.durable);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Could not load business knowledge.");
      })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [path]);

  async function confirm(candidate: Candidate) {
    setBusy(true); setError(""); setNotice("");
    try {
      const response = await fetch(path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: candidate.kind, definition: candidate.definition, confirmed: true }),
      });
      if (!response.ok) throw new Error("Confirmation failed. Check the definition or storage limit.");
      const entry = await response.json() as KnowledgeEntry;
      setEntries(old => [entry, ...old.filter(item => item.id !== entry.id)]);
      setNotice("Definition confirmed. It will guide subsequent local research.");
    } catch (err) { setError(err instanceof Error ? err.message : "Confirmation failed."); }
    finally { setBusy(false); }
  }

  async function remove(entry: KnowledgeEntry) {
    setBusy(true); setError(""); setNotice("");
    try {
      const response = await fetch(`${path}/${encodeURIComponent(entry.id)}`, { method: "DELETE" });
      if (!response.ok) throw new Error("Could not remove the definition.");
      setEntries(old => old.filter(item => item.id !== entry.id));
      setNotice("Definition removed.");
    } catch { setError("Could not remove the definition."); }
    finally { setBusy(false); }
  }

  const candidates = knowledgeCandidates(preview);
  return <details className="rounded-xl border border-[var(--aae-border)] p-3 text-sm">
    <summary className="cursor-pointer font-medium">Business knowledge · {entries.length} confirmed{candidates.length ? ` · ${candidates.length} proposed` : ""}</summary>
    <p className="my-2 text-xs text-[var(--aae-text-muted)]">
      This conversation and dataset snapshot only. Confirmed definitions guide local AI; they are not verified calculations.
      {durable === false && " Storage is process-local until restart."}
      {durable === true && " Stored on this server until removed."}
    </p>
    {error && <p role="alert" className="text-xs">{error}</p>}
    {notice && <p role="status" className="text-xs">{notice}</p>}
    {entries.map(entry => <div key={entry.id} className="flex items-start justify-between gap-2 border-t border-[var(--aae-border)] py-2">
      <div className="min-w-0 break-words">
        <p className="font-medium">{label(entry.kind, entry.definition)}</p>
        <p className="text-xs text-[var(--aae-text-muted)]">{description(entry.kind, entry.definition)}</p>
      </div>
      <button type="button" disabled={disabled || busy} onClick={() => void remove(entry)}
        className="rounded border border-[var(--aae-border)] px-2 py-1 text-xs">Remove</button>
    </div>)}
    {candidates.map((candidate, i) => <div key={i} className="border-t border-[var(--aae-border)] py-2">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 break-words">
          <p className="font-medium">{label(candidate.kind, candidate.definition)}</p>
          <p className="text-xs text-[var(--aae-text-muted)]">{description(candidate.kind, candidate.definition)}</p>
        </div>
        <button type="button" disabled={disabled || busy || durable === null}
          onClick={() => void confirm(candidate)}
          className="rounded border border-[var(--aae-border)] px-2 py-1 text-xs">Confirm definition</button>
      </div>
      {candidate.checks.map((check, index) => <p key={index} className="mt-1 text-xs text-amber-500">{check}</p>)}
    </div>)}
  </details>;
}
