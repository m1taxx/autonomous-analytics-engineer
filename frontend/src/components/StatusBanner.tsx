import { AlertCircle, Loader2 } from "lucide-react";

interface LoadingBannerProps {
  label: string;
}

export function LoadingBanner({ label }: LoadingBannerProps) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] px-4 py-3 text-sm text-[var(--aae-text-muted)]">
      <Loader2 className="h-4 w-4 animate-spin text-[var(--aae-accent)]" />
      <span>{label}</span>
    </div>
  );
}

interface ErrorBannerProps {
  message: string;
}

export function ErrorBanner({ message }: ErrorBannerProps) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-700 dark:text-rose-300"
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{message}</span>
    </div>
  );
}
