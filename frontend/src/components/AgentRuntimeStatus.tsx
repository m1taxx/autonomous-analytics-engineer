import { useEffect, useState } from "react";
import type { AgentChatMessage } from "../types/api";

const LABELS: Record<string, string> = {
  planning: "Planning",
  executing_tools: "Executing analytical tools",
  validating: "Validating evidence",
  interpreting: "Generating interpretation",
  responding: "Preparing response",
};

export function AgentRuntimeStatus({ enabled }: { enabled: boolean }) {
  const [status, setStatus] = useState<{ status: string; model: string } | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    setStatus(null);
    fetch("/api/v1/llm/status", { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Status unavailable");
        return response.json();
      })
      .then((data) => { if (!controller.signal.aborted) setStatus(data); })
      .catch(() => {});
    return () => controller.abort();
  }, [enabled]);
  if (!enabled) return null;
  const label = status?.status === "ready" ? `${status.model} · available`
    : status?.status === "model_missing" ? `${status.model} · not installed`
    : status?.status === "disabled" ? "LLM not configured"
    : status?.status === "unreachable" ? "Ollama unreachable"
    : "LLM status unavailable";
  return <span className="text-xs text-[var(--aae-text-muted)]">{label}</span>;
}

export function AgentProgress({ message, active }: { message: AgentChatMessage; active: boolean }) {
  const phases = message.phases ?? [];
  const stage = phases[phases.length - 1];
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!active) return;
    const tick = () => setElapsed(Math.max(0, (Date.now() - Date.parse(message.createdAt)) / 1000));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [active, message.createdAt]);
  if (active && !message.meta) {
    return <p role="status" className="aae-rich-progress text-xs text-[var(--aae-text-muted)]">
      <span aria-hidden="true" /> {LABELS[stage?.stage ?? "planning"] ?? "Processing"} · {Math.round(elapsed)}s
    </p>;
  }
  if (message.interrupted || !message.meta) {
    return <p className="text-xs text-[var(--aae-text-muted)]" role={message.errorMessage ? "alert" : undefined}>
      {message.errorMessage || "Response interrupted"}
    </p>;
  }
  return (
    <div className="space-y-1 text-xs text-[var(--aae-text-muted)]">
      <p>{message.meta.provider} · {message.meta.model}
        {message.meta.elapsed_ms != null ? ` · ${(message.meta.elapsed_ms / 1000).toFixed(1)}s` : ""}
        {message.meta.used_fallback && message.meta.provider !== "deterministic" ? " · fallback" : ""}
      </p>
      {message.meta.used_fallback && message.meta.fallback_reason ? <details><summary>Response details</summary><p>{message.meta.fallback_reason}</p></details> : null}
      {phases.length > 1 ? <details>
        <summary>Stage timings</summary>
        {phases.slice(1).map((phase, index) => (
          <p key={index}>{LABELS[phases[index].stage] ?? phases[index].stage}: {(phase.previous_stage_ms / 1000).toFixed(1)}s</p>
        ))}
      </details> : null}
    </div>
  );
}
