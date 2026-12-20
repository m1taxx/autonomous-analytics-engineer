import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowUp,
  CircleX,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  MessageSquarePlus,
  Plus,
  ShieldCheck,
  Square,
  Table2,
  Trash2,
} from "lucide-react";
import { streamAgent } from "../api/client";
import { AgentProgress, AgentRuntimeStatus } from "../components/AgentRuntimeStatus";
import { PlotlyChart } from "../components/PlotlyChart";
import { ErrorBanner } from "../components/StatusBanner";
import type {
  AgentChatMessage,
  AgentEvidenceRef,
  AgentMessageMeta,
  AgentPlanEvent,
  AgentValidationCheck,
  ChatChartItem,
  ChatToolCall,
} from "../types/api";

const SESSIONS_STORAGE_KEY = "aae-analytics-workspace-sessions-v1";
const MAX_STORED_MESSAGES = 40;

interface WorkspaceDatasetItem {
  id: string;
  name: string;
  format: "csv" | "xlsx" | "parquet" | "other";
  sizeBytes: number;
  file?: File;
}

interface WorkspaceChatSession {
  id: string;
  title: string;
  datasetId: string | null;
  messages: AgentChatMessage[];
  updatedAt: string;
}

interface WarehouseStatus {
  duckdb_available: boolean;
  parquet_available: boolean;
  default_engine: string;
  supported_formats: string[];
  install_hint: string | null;
}

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function renderInlineMarkdown(text: string) {
  return text.split("\n").map((line, lineIndex) => (
    <p key={lineIndex} className={lineIndex > 0 ? "mt-1.5" : undefined}>
      {line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((segment, index) =>
        segment.startsWith("**") && segment.endsWith("**") && segment.length > 4 ? (
          <strong key={index}>{segment.slice(2, -2)}</strong>
        ) : segment.startsWith("`") && segment.endsWith("`") && segment.length > 2 ? (
          <code key={index} className="font-mono">{segment.slice(1, -1)}</code>
        ) : (
          <span key={index}>{segment}</span>
        ),
      )}
    </p>
  ));
}

function toolState(status: string): "success" | "error" | "warning" {
  if (status === "ok" || status === "done") return "success";
  if (status === "error" || status === "failed") return "error";
  return "warning";
}

function validationState(msg: AgentChatMessage): "error" | "warning" | "success" | null {
  if (msg.meta?.validation_ok === false || msg.validation?.some((check) => check.status === "error")) {
    return "error";
  }
  if (msg.validation?.some((check) => check.status === "warn")) return "warning";
  if (msg.meta?.validation_ok === true) return "success";
  return null;
}

function detectFormat(name: string): WorkspaceDatasetItem["format"] {
  const lower = name.toLowerCase();
  if (lower.endsWith(".csv")) return "csv";
  if (lower.endsWith(".xlsx") || lower.endsWith(".xls")) return "xlsx";
  if (lower.endsWith(".parquet")) return "parquet";
  return "other";
}

function loadSessions(): WorkspaceChatSession[] {
  try {
    const raw = window.localStorage.getItem(SESSIONS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (s): s is WorkspaceChatSession =>
        Boolean(s) &&
        typeof s === "object" &&
        typeof (s as WorkspaceChatSession).id === "string" &&
        typeof (s as WorkspaceChatSession).title === "string" &&
        Array.isArray((s as WorkspaceChatSession).messages),
    );
  } catch {
    return [];
  }
}

function saveSessions(sessions: WorkspaceChatSession[]): void {
  try {
    const slim = sessions.slice(0, 20).map((s) => ({
      id: s.id,
      title: s.title,
      datasetId: s.datasetId,
      updatedAt: s.updatedAt,
      messages: s.messages.slice(-MAX_STORED_MESSAGES).map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        createdAt: m.createdAt,
        plan: m.plan,
        phases: m.phases,
        interrupted: m.interrupted,
        tools: m.tools,
        validation: m.validation,
        evidence: m.evidence,
        meta: m.meta,
      })),
    }));
    window.localStorage.setItem(SESSIONS_STORAGE_KEY, JSON.stringify(slim));
  } catch {
    // ignore storage errors
  }
}

export interface AnalyticsWorkspaceViewProps {
  initialFile: File | null;
  sheet: string;
  dark: boolean;
  useLlm: boolean;
  onUseLlmChange: (next: boolean) => void;
}

export function AnalyticsWorkspaceView({
  initialFile,
  sheet,
  dark,
  useLlm,
  onUseLlmChange,
}: AnalyticsWorkspaceViewProps) {
  const [datasets, setDatasets] = useState<WorkspaceDatasetItem[]>(() => {
    if (!initialFile) return [];
    return [
      {
        id: makeId("ds"),
        name: initialFile.name,
        format: detectFormat(initialFile.name),
        sizeBytes: initialFile.size,
        file: initialFile,
      },
    ];
  });
  const [activeDatasetId, setActiveDatasetId] = useState<string | null>(
    () => (datasets[0]?.id ?? null),
  );
  const [sessions, setSessions] = useState<WorkspaceChatSession[]>(() => {
    const loaded = loadSessions();
    if (loaded.length > 0) return loaded;
    return [
      {
        id: makeId("chat"),
        title: "Retention analysis",
        datasetId: null,
        messages: [],
        updatedAt: new Date().toISOString(),
      },
    ];
  });
  const [activeSessionId, setActiveSessionId] = useState<string>(
    () => sessions[0]?.id ?? "",
  );
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [activeResponseId, setActiveResponseId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [warehouseStatus, setWarehouseStatus] = useState<WarehouseStatus | null>(
    null,
  );
  const [showEvidenceId, setShowEvidenceId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    saveSessions(sessions);
  }, [sessions]);

  useEffect(() => {
    if (!initialFile) return;
    setDatasets((prev) => {
      if (prev.some((d) => d.name === initialFile.name && d.sizeBytes === initialFile.size)) {
        return prev;
      }
      const next: WorkspaceDatasetItem = {
        id: makeId("ds"),
        name: initialFile.name,
        format: detectFormat(initialFile.name),
        sizeBytes: initialFile.size,
        file: initialFile,
      };
      setActiveDatasetId(next.id);
      return [next, ...prev];
    });
  }, [initialFile]);

  useEffect(() => {
    let active = true;
    fetch("/api/v1/warehouse/status")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: WarehouseStatus | null) => {
        if (active && data) setWarehouseStatus(data);
      })
      .catch(() => {
        // optional status probe
      });
    return () => {
      active = false;
    };
  }, []);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? sessions[0] ?? null,
    [sessions, activeSessionId],
  );
  const activeDataset = useMemo(
    () => datasets.find((d) => d.id === activeDatasetId) ?? datasets[0] ?? null,
    [datasets, activeDatasetId],
  );

  function handleUploadFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const added: WorkspaceDatasetItem[] = Array.from(fileList).map((f) => ({
      id: makeId("ds"),
      name: f.name,
      format: detectFormat(f.name),
      sizeBytes: f.size,
      file: f,
    }));
    setDatasets((prev) => [...added, ...prev]);
    setActiveDatasetId(added[0].id);
  }

  function handleNewChat() {
    const newSession: WorkspaceChatSession = {
      id: makeId("chat"),
      title: activeDataset ? `${activeDataset.name.split(".")[0]} chat` : "New analysis",
      datasetId: activeDataset?.id ?? null,
      messages: [],
      updatedAt: new Date().toISOString(),
    };
    setSessions((prev) => [newSession, ...prev]);
    setActiveSessionId(newSession.id);
  }

  function handleDeleteChat(id: string) {
    setSessions((prev) => {
      const remaining = prev.filter((s) => s.id !== id);
      if (remaining.length === 0) {
        const fallback: WorkspaceChatSession = {
          id: makeId("chat"),
          title: "Retention analysis",
          datasetId: activeDataset?.id ?? null,
          messages: [],
          updatedAt: new Date().toISOString(),
        };
        setActiveSessionId(fallback.id);
        return [fallback];
      }
      if (activeSessionId === id) {
        setActiveSessionId(remaining[0].id);
      }
      return remaining;
    });
  }

  async function handleSend() {
    const trimmed = input.trim();
    if (!trimmed || sending || !activeSession) return;
    if (!activeDataset?.file) {
      setError("Upload or select a dataset in the Datasets sidebar first.");
      return;
    }

    setError(null);
    setInput("");
    setSending(true);

    const userMsg: AgentChatMessage = {
      id: makeId("user"),
      role: "user",
      content: trimmed,
      createdAt: new Date().toISOString(),
    };
    const assistantId = makeId("assistant");
    setActiveResponseId(assistantId);
    const assistantMsg: AgentChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
      tools: [],
      charts: [],
      validation: [],
      evidence: [],
    };

    const nextHistory = activeSession.messages
      .slice(-20)
      .map((m) => ({ role: m.role, content: m.content }));

    setSessions((prev) =>
      prev.map((s) =>
        s.id === activeSession.id
          ? {
              ...s,
              title: s.messages.length === 0 ? trimmed.slice(0, 36) : s.title,
              datasetId: activeDataset.id,
              updatedAt: new Date().toISOString(),
              messages: [...s.messages, userMsg, assistantMsg],
            }
          : s,
      ),
    );

    const controller = new AbortController();
    abortRef.current = controller;

    const patchAssistant = (
      updater: (prev: AgentChatMessage) => AgentChatMessage,
    ) => {
      setSessions((prev) =>
        prev.map((s) =>
          s.id === activeSession.id
            ? {
                ...s,
                messages: s.messages.map((m) =>
                  m.id === assistantId ? updater(m) : m,
                ),
              }
            : s,
        ),
      );
    };

    try {
      const extraFiles = datasets
        .filter((d) => d.id !== activeDataset.id && Boolean(d.file))
        .map((d) => d.file as File);
      await streamAgent(
        {
          file: activeDataset.file,
          extraFiles,
          message: trimmed,
          history: nextHistory,
          sheet,
          useLlm,
        },
        {
          onPhase: (phase) => patchAssistant((m) => ({ ...m, phases: [...(m.phases ?? []), phase] })),
          onPlan: (plan: AgentPlanEvent) =>
            patchAssistant((m) => ({ ...m, plan })),
          onTool: (tool: ChatToolCall) =>
            patchAssistant((m) => {
              const existing = m.tools ?? [];
              const idx = existing.findIndex((t) => t.tool === tool.tool);
              const next =
                idx >= 0
                  ? existing.map((t, i) => (i === idx ? tool : t))
                  : [...existing, tool];
              return { ...m, tools: next };
            }),
          onValidation: (check: AgentValidationCheck) =>
            patchAssistant((m) => ({
              ...m,
              validation: [...(m.validation ?? []), check],
            })),
          onEvidence: (refs: AgentEvidenceRef[]) =>
            patchAssistant((m) => ({ ...m, evidence: refs })),
          onChart: (chart: ChatChartItem) =>
            patchAssistant((m) => ({
              ...m,
              charts: [...(m.charts ?? []), chart],
            })),
          onToken: (delta: string) =>
            patchAssistant((m) => ({ ...m, content: m.content + delta })),
          onDone: (meta: AgentMessageMeta) =>
            patchAssistant((m) => ({ ...m, meta })),
        },
        controller.signal,
      );
    } catch (err) {
      patchAssistant((m) => ({ ...m, interrupted: true }));
      if ((err as { name?: string })?.name !== "AbortError") {
        setError(err instanceof Error ? err.message : "Agent request failed.");
      }
    } finally {
      setSending(false);
      setActiveResponseId(null);
      abortRef.current = null;
    }
  }

  return (
    <div className="space-y-4">
      <div className="glass-card flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--aae-border)] px-5 py-3">
        <div className="flex items-center gap-3">
          <span className="text-lg font-semibold italic tracking-tight text-[var(--aae-text)]">
            AAE
          </span>
          <span className="text-sm text-[var(--aae-muted)]">
            Analytics Workspace
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--aae-border)] px-2.5 py-1 text-xs text-[var(--aae-muted)]">
            <Database className="h-3.5 w-3.5" />
            {warehouseStatus?.default_engine === "duckdb" ? "DuckDB" : "SQLite"}
          </span>
          <button
            type="button"
            onClick={() => onUseLlmChange(!useLlm)}
            className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/25"
          >
            {useLlm ? "Ollama" : "Deterministic"}
          </button>
          <AgentRuntimeStatus enabled={useLlm} />
        </div>
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[260px_1fr]">
        <aside className="glass-card flex flex-col gap-5 rounded-2xl border border-[var(--aae-border)] p-4">
          <section>
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--aae-muted)]">
                Datasets
              </h3>
              <button
                type="button"
                aria-label="Add dataset"
                onClick={() => fileInputRef.current?.click()}
                className="rounded-lg p-1 text-[var(--aae-muted)] transition hover:bg-white/10 hover:text-[var(--aae-text)]"
              >
                <Plus className="h-4 w-4" />
              </button>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".csv,.xlsx,.xls,.parquet"
                className="hidden"
                onChange={(e) => handleUploadFiles(e.target.files)}
              />
            </div>

            {datasets.length === 0 ? (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="w-full rounded-xl border border-dashed border-[var(--aae-border)] px-3 py-4 text-center text-xs text-[var(--aae-muted)] transition hover:border-violet-400/50 hover:text-[var(--aae-text)]"
              >
                Upload CSV, Excel, or Parquet
              </button>
            ) : (
              <ul className="space-y-1.5">
                {datasets.map((ds) => {
                  const active = ds.id === activeDataset?.id;
                  return (
                    <li key={ds.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveDatasetId(ds.id);
                          const existing = sessions.find(
                            (s) => s.datasetId === ds.id,
                          );
                          if (existing) {
                            setActiveSessionId(existing.id);
                          } else {
                            const fresh: WorkspaceChatSession = {
                              id: makeId("chat"),
                              title: `${ds.name.split(".")[0]} analysis`,
                              datasetId: ds.id,
                              messages: [],
                              updatedAt: new Date().toISOString(),
                            };
                            setSessions((prev) => [fresh, ...prev]);
                            setActiveSessionId(fresh.id);
                          }
                        }}
                        className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-sm transition ${
                          active
                            ? "bg-violet-500/20 text-[var(--aae-text)]"
                            : "text-[var(--aae-muted)] hover:bg-white/5 hover:text-[var(--aae-text)]"
                        }`}
                      >
                        {ds.format === "xlsx" ? (
                          <FileSpreadsheet className="h-4 w-4 shrink-0 text-violet-300" />
                        ) : (
                          <Table2 className="h-4 w-4 shrink-0 text-violet-300" />
                        )}
                        <span className="truncate">{ds.name}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="border-t border-[var(--aae-border)] pt-4">
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--aae-muted)]">
                Chats
              </h3>
              <button
                type="button"
                aria-label="New chat"
                onClick={handleNewChat}
                className="rounded-lg p-1 text-[var(--aae-muted)] transition hover:bg-white/10 hover:text-[var(--aae-text)]"
              >
                <MessageSquarePlus className="h-4 w-4" />
              </button>
            </div>
            <ul className="space-y-1">
              {sessions.map((s) => {
                const active = s.id === activeSession?.id;
                return (
                  <li key={s.id} className="group flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        setActiveSessionId(s.id);
                        if (
                          s.datasetId &&
                          datasets.some((d) => d.id === s.datasetId)
                        ) {
                          setActiveDatasetId(s.datasetId);
                        }
                      }}
                      className={`min-w-0 flex-1 truncate rounded-xl px-2.5 py-2 text-left text-sm transition ${
                        active
                          ? "bg-white/10 font-medium text-[var(--aae-text)]"
                          : "text-[var(--aae-muted)] hover:bg-white/5 hover:text-[var(--aae-text)]"
                      }`}
                    >
                      {s.title}
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete chat ${s.title}`}
                      onClick={() => handleDeleteChat(s.id)}
                      className="rounded-lg p-1 text-[var(--aae-muted)] opacity-0 transition hover:text-rose-300 group-hover:opacity-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        </aside>

        <section className="glass-card flex min-h-[540px] flex-col rounded-2xl border border-[var(--aae-border)] p-5">
          <div className="mb-4 flex items-center justify-between gap-3">
            <h2 className="text-xl font-semibold text-[var(--aae-text)]">
              {activeSession?.title ?? "Analytics Workspace"}
            </h2>
            {activeDataset ? (
              <span className="rounded-full border border-[var(--aae-border)] px-2.5 py-0.5 text-xs text-[var(--aae-muted)]">
                {activeDataset.name}
              </span>
            ) : null}
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto pr-1">
            {activeSession && activeSession.messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--aae-border)] p-8 text-center">
                <p className="text-sm font-medium text-[var(--aae-text)]">
                  Ask anything about your data
                </p>
                <p className="mt-1 text-xs text-[var(--aae-muted)]">
                  Compare retention, check A/B groups, run SQL, or inspect anomalies
                </p>
              </div>
            ) : null}

            {activeSession?.messages.map((msg) => (
              <div key={msg.id} className="space-y-2.5">
                {msg.role === "user" ? (
                  <div className="ml-auto max-w-[85%] rounded-2xl border border-violet-400/20 bg-violet-500/15 px-4 py-3 text-sm text-[var(--aae-text)]">
                    {msg.content}
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {(msg.tools ?? []).map((t) => {
                        const state = toolState(t.status);
                        const color = state === "success"
                          ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                          : state === "error"
                            ? "border-rose-500/35 bg-rose-500/10 text-rose-300"
                            : "border-amber-500/35 bg-amber-500/10 text-amber-300";
                        return (
                          <span
                            key={`${msg.id}-${t.tool}`}
                            data-tool-state={state}
                            title={`${t.status}: ${t.summary}`}
                            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs ${color}`}
                          >
                            {state === "success" ? (
                              <CheckCircle2 className="h-3 w-3" />
                            ) : state === "error" ? (
                              <CircleX className="h-3 w-3" />
                            ) : (
                              <AlertTriangle className="h-3 w-3" />
                            )}
                            {t.tool}
                          </span>
                        );
                      })}
                      {validationState(msg) === "success" ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 text-xs text-emerald-300">
                          <ShieldCheck className="h-3 w-3" />
                          Validated
                        </span>
                      ) : validationState(msg) === "error" ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-rose-500/35 bg-rose-500/10 px-2.5 py-0.5 text-xs text-rose-300">
                          <CircleX className="h-3 w-3" />
                          Validation failed
                        </span>
                      ) : validationState(msg) === "warning" ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/35 bg-amber-500/10 px-2.5 py-0.5 text-xs text-amber-300">
                          <AlertTriangle className="h-3 w-3" />
                          Validation warning
                        </span>
                      ) : null}
                      {(msg.evidence ?? []).length > 0 ? (
                        <button
                          type="button"
                          onClick={() =>
                            setShowEvidenceId(
                              showEvidenceId === msg.id ? null : msg.id,
                            )
                          }
                          className="rounded-full border border-[var(--aae-border)] px-2.5 py-0.5 text-xs text-[var(--aae-muted)] hover:text-[var(--aae-text)]"
                        >
                          Evidence ({msg.evidence?.length ?? 0})
                        </button>
                      ) : null}
                    </div>

                    {msg.content ? (
                      <div className="rounded-2xl border border-[var(--aae-border)] bg-white/[0.03] px-4 py-3 text-sm leading-relaxed text-[var(--aae-text)]">
                        {renderInlineMarkdown(msg.content)}
                      </div>
                    ) : null}

                    <AgentProgress message={msg} active={sending && msg.id === activeResponseId} />

                    {showEvidenceId === msg.id && (msg.evidence ?? []).length > 0 ? (
                      <div className="rounded-xl border border-[var(--aae-border)] bg-white/[0.02] p-3 text-xs">
                        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                          {(msg.evidence ?? []).map((ref) => (
                            <div
                              key={ref.id}
                              className="flex items-center justify-between rounded-lg bg-white/[0.03] px-2.5 py-1.5"
                            >
                              <span className="text-[var(--aae-muted)]">
                                {ref.label}
                              </span>
                              <span className="font-medium text-[var(--aae-text)]">
                                {ref.display}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    {(msg.charts ?? []).map((chart) => (
                      <div
                        key={chart.id}
                        className="rounded-2xl border border-[var(--aae-border)] bg-white/[0.03] p-4"
                      >
                        <p className="mb-2 text-sm font-medium text-[var(--aae-text)]">
                          {chart.title}
                        </p>
                        <PlotlyChart figure={chart.figure} dark={dark} />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          <form
            className="mt-4 flex items-center gap-2 rounded-2xl border border-[var(--aae-border)] bg-white/[0.03] px-3 py-2"
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask anything about your data..."
              className="w-full bg-transparent px-2 text-sm text-[var(--aae-text)] placeholder:text-[var(--aae-muted)] focus:outline-none"
            />
            <button
              type={sending ? "button" : "submit"}
              onClick={sending ? () => abortRef.current?.abort() : undefined}
              disabled={!sending && !input.trim()}
              aria-label={sending ? "Stop response" : "Send message"}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-violet-400/50 bg-violet-500/20 text-violet-200 transition hover:bg-violet-500/35 disabled:opacity-40"
            >
              {sending ? (
                <Square className="h-4 w-4" />
              ) : (
                <ArrowUp className="h-4 w-4" />
              )}
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
