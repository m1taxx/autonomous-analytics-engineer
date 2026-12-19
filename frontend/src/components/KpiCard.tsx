interface KpiCardProps {
  label: string;
  value: string | number;
  hint?: string;
  tone?: "default" | "good" | "warn" | "bad";
}

export function KpiCard({ label, value, hint, tone = "default" }: KpiCardProps) {
  const toneClass =
    tone === "good"
      ? "text-emerald-600 dark:text-emerald-400"
      : tone === "warn"
        ? "text-amber-600 dark:text-amber-400"
        : tone === "bad"
          ? "text-rose-600 dark:text-rose-400"
          : "text-[var(--aae-text)]";

  return (
    <div className="rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-[var(--aae-text-muted)]">
        {label}
      </p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${toneClass}`}>{value}</p>
      {hint ? (
        <p className="mt-1 text-xs text-[var(--aae-text-muted)]">{hint}</p>
      ) : null}
    </div>
  );
}
