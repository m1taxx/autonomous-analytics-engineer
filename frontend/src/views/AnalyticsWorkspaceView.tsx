import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  Database,
  ArrowRight,
  FileText,
  MessageSquare,
  Paperclip,
  ShieldCheck,
  Users,
  Sparkles,
  Upload,
  Zap,
  FileSpreadsheet,
  Plus,
  Square,
  Table2,
  Trash2,
} from "lucide-react";
import { streamAgent } from "../api/client";
import { datasetScopeKey, newConversationId } from "../utils/conversation";
import workspacePrism from "../assets/workspacePrism";
import { ArtifactsPanel } from "../components/ArtifactsPanel";
import { BusinessKnowledgePanel } from "../components/BusinessKnowledgePanel";
import { ProviderSwitcher } from "../components/ProviderSwitcher";
import { ResearchTimeline } from "../components/ResearchTimeline";
import { RichAgentMessage } from "../components/RichAgentMessage";
import { ErrorBanner } from "../components/StatusBanner";
import type {
  AgentChatMessage,
  AgentEvidenceRef,
  AgentMessageMeta,
  AgentPlanEvent,
  AgentValidationCheck,
  ArtifactRecord,
  ArtifactVersion,
  ChatChartItem,
  ChatToolCall,
  ResearchMode,
  ResearchTimelineStep,
} from "../types/api";

const SESSIONS_STORAGE_KEY = "aae-analytics-workspace-sessions-v1";
const MAX_STORED_MESSAGES = 40;

interface WorkspaceDatasetItem {
  id: string;
  name: string;
  format: "csv" | "xlsx" | "parquet" | "other";
  sizeBytes: number;
  file?: File;
  datasetFingerprint?: string;
}

interface WorkspaceChatSession {
  id: string;
  title: string;
  datasetId: string | null;
  datasetKey?: string;
  conversationId?: string;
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
    ).map((s) => ({
      ...s,
      messages: s.messages.map((m) => ({
        ...m,
        interrupted: m.interrupted || (m.role === "assistant" && !m.meta),
        artifacts: (m.artifacts ?? m.meta?.artifacts ?? []).map((art) => ({
          ...art,
          versions: art.versions.map((v) => ({ ...v, verified: false, client_supplied: true })),
        })),
      })),
    }));
  } catch {
    return [];
  }
}

function saveSessions(sessions: WorkspaceChatSession[]): boolean {
  try {
    const slim = [...sessions].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)).slice(0, 20).map((s) => ({
      id: s.id,
      title: s.title,
      datasetId: s.datasetId,
      datasetKey: s.datasetKey,
      conversationId: s.conversationId,
      updatedAt: s.updatedAt,
      messages: s.messages.slice(-MAX_STORED_MESSAGES).map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        createdAt: m.createdAt,
        plan: m.plan,
        phases: m.phases,
        interrupted: m.interrupted,
        errorMessage: m.errorMessage,
        tools: m.tools,
        validation: m.validation,
        evidence: m.evidence,
        timeline: m.timeline ?? m.meta?.timeline,
        artifacts: m.artifacts ?? m.meta?.artifacts,
        meta: m.meta ? { ...m.meta, timeline: undefined, artifacts: undefined } : undefined,
      })),
    }));
    // Bound storage to roughly 3 MiB of UTF-16 text; retain newest chats first.
    while (slim.length > 1 && JSON.stringify(slim).length > 1_500_000) slim.pop();
    while (slim[0]?.messages.length > 2 && JSON.stringify(slim).length > 1_500_000) {
      slim[0].messages.shift();
    }
    const encoded = JSON.stringify(slim);
    if (encoded.length > 1_500_000) return false;
    window.localStorage.setItem(SESSIONS_STORAGE_KEY, encoded);
    return true;
  } catch {
    return false;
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
        title: "New analysis",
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
  const [storageError, setStorageError] = useState(false);
  const [researchMode, setResearchMode] = useState<ResearchMode>("fast");
  const [artifactsOpen, setArtifactsOpen] = useState(false);
  const [warehouseStatus, setWarehouseStatus] = useState<WarehouseStatus | null>(
    null,
  );
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const messageListRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);
  const abortRef = useRef<AbortController | null>(null);


  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    setStorageError(!saveSessions(sessions));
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
  const knowledgeMessage = [...(activeSession?.messages ?? [])].reverse().find(
    (m) => m.meta?.knowledge_scope && m.meta.dataset_fingerprint === activeDataset?.datasetFingerprint,
  );
  const knowledgeScope = knowledgeMessage?.meta?.knowledge_scope;
  const knowledgePreview = [...(activeSession?.messages ?? [])].reverse()
    .filter((m) => knowledgeScope && m.meta?.knowledge_scope === knowledgeScope)
    .flatMap((m) => [...(m.timeline ?? m.meta?.timeline ?? [])].reverse())
    .find((step) => step.action === "semantic_context")?.result_preview;
  const sessionArtifacts = useMemo(() => {
    const activeFp = activeDataset?.datasetFingerprint ?? null;
    const byId = new Map<string, ArtifactRecord>();
    for (const msg of activeSession?.messages ?? []) {
      for (const art of msg.artifacts ?? msg.meta?.artifacts ?? []) {
        const artFp =
          art.dataset_fingerprint ??
          art.versions?.at(-1)?.dataset_fingerprint ??
          null;
        if (activeFp && artFp && artFp !== activeFp) continue;
        const previous = byId.get(art.id);
        if (
          art.kind === "dashboard" && previous?.kind === "dashboard"
          && artFp && artFp === previous.dataset_fingerprint
          && art.dataset === previous.dataset
        ) {
          const versions = new Map<number, ArtifactVersion>(previous.versions.map((v) => [
            v.version, { ...v, verified: false, client_supplied: true },
          ]));
          for (const v of art.versions) versions.set(v.version, v);
          byId.set(art.id, {
            ...art,
            versions: [...versions.values()].sort((a, b) => a.version - b.version).slice(-4),
          });
        } else {
          byId.set(art.id, art);
        }
      }
    }
    return Array.from(byId.values());
  }, [activeSession?.messages, activeDataset?.datasetFingerprint]);

  useEffect(() => {
    const list = messageListRef.current;
    if (list && sending) list.scrollTop = list.scrollHeight;
  }, [activeSession?.messages, sending]);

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
    if (fileInputRef.current) fileInputRef.current.value = "";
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

  async function handleDeleteChat(id: string) {
    if (sending) return;
    const session = sessions.find((s) => s.id === id);
    if (session?.conversationId) {
      setSending(true);
      try {
        const response = await fetch(`/api/v1/agent/memory/${session.conversationId}`, { method: "DELETE" });
        if (!response.ok) throw new Error("Memory deletion failed.");
      } catch {
        setError("Could not delete server research memory. Try again.");
        return;
      } finally {
        setSending(false);
      }
    }
    setSessions((prev) => {
      const remaining = prev.filter((s) => s.id !== id);
      if (remaining.length === 0) {
        const fallback: WorkspaceChatSession = {
          id: makeId("chat"),
          title: "New analysis",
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

  async function handleSend(raw = input) {
    const trimmed = raw.trim();
    if (!trimmed || sending || !activeSession) return;
    if (!activeDataset?.file) {
      setError("Upload or select a dataset in the Datasets sidebar first.");
      return;
    }

    setError(null);
    setSending(true);
    const extraFiles = datasets
      .filter((d) => d.id !== activeDataset.id && Boolean(d.file))
      .map((d) => d.file as File)
      .slice(0, 10);
    let datasetKey: string;
    try {
      datasetKey = await datasetScopeKey(activeDataset.file, extraFiles, sheet);
    } catch {
      setSending(false);
      setError("Could not verify dataset identity. Reattach the files.");
      return;
    }
    if (activeSession.messages.length && activeSession.datasetKey !== datasetKey) {
      setSending(false);
      setError("This chat belongs to a different or legacy dataset scope. Reattach the original files and sheet, or start a new chat.");
      return;
    }
    const conversationId = activeSession.datasetKey === datasetKey && activeSession.conversationId
      ? activeSession.conversationId : newConversationId();
    setInput("");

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
      .filter((m) => !m.interrupted && m.content.trim())
      .slice(-20)
      .map((m) => ({ role: m.role, content: m.content }));

    setSessions((prev) =>
      prev.map((s) =>
        s.id === activeSession.id
          ? {
              ...s,
              title: s.messages.length === 0 ? trimmed.slice(0, 36) : s.title,
              datasetId: activeDataset.id,
              datasetKey,
              conversationId,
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
      await streamAgent(
        {
          file: activeDataset.file,
          extraFiles,
          message: trimmed,
          history: nextHistory,
          conversationId,
          sheet,
          useLlm: researchMode === "deterministic" ? false : useLlm,
          researchMode,
          activeArtifacts: sessionArtifacts,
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
          onTimelineStep: (step: ResearchTimelineStep) =>
            patchAssistant((m) => {
              const existing = m.timeline ?? [];
              const idx = existing.findIndex((s) => s.step_id === step.step_id);
              const next =
                idx >= 0
                  ? existing.map((s, i) => (i === idx ? { ...s, ...step } : s))
                  : [...existing, step];
              return { ...m, timeline: next };
            }),
          onArtifact: (artifact: ArtifactRecord) => {
            setArtifactsOpen(true);
            const artFp =
              artifact.dataset_fingerprint ??
              artifact.versions?.at(-1)?.dataset_fingerprint;
            if (artFp) {
              setDatasets((prev) =>
                prev.map((d) =>
                  d.id === activeDataset.id && d.datasetFingerprint !== artFp
                    ? { ...d, datasetFingerprint: artFp }
                    : d,
                ),
              );
            }
            patchAssistant((m) => {
              const existing = m.artifacts ?? [];
              const idx = existing.findIndex((a) => a.id === artifact.id);
              const next =
                idx >= 0
                  ? existing.map((a, i) => (i === idx ? artifact : a))
                  : [...existing, artifact];
              return { ...m, artifacts: next };
            });
          },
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
            patchAssistant((m) => ({
              ...m,
              content: m.content + delta,
              preliminary: true,
            })),
          onReplace: ({
            text,
            verified,
            preliminary,
          }: {
            text: string;
            verified?: boolean;
            preliminary?: boolean;
          }) =>
            patchAssistant((m) => ({
              ...m,
              content: text.trim() ? text : m.content,
              preliminary: preliminary ?? !verified,
            })),
          onDone: (meta: AgentMessageMeta) => {
            if (meta.artifacts && meta.artifacts.length > 0) setArtifactsOpen(true);
            const metaFp =
              meta.dataset_fingerprint ??
              meta.artifacts?.find((a) => a.dataset_fingerprint)?.dataset_fingerprint;
            if (metaFp) {
              setDatasets((prev) =>
                prev.map((d) =>
                  d.id === activeDataset.id && d.datasetFingerprint !== metaFp
                    ? { ...d, datasetFingerprint: metaFp }
                    : d,
                ),
              );
            }
            patchAssistant((m) => ({
              ...m,
              meta,
              timeline: meta.timeline?.length ? meta.timeline : m.timeline,
              artifacts: meta.artifacts?.length ? meta.artifacts : m.artifacts,
              preliminary: false,
            }));
          },
        },
        controller.signal,
      );
    } catch (err) {
      const aborted = (err as { name?: string })?.name === "AbortError";
      const errorMessage = aborted ? undefined : err instanceof Error ? err.message : "Agent request failed.";
      patchAssistant((m) => ({ ...m, interrupted: true, errorMessage }));
      if (errorMessage) setError(errorMessage);
    } finally {
      setSending(false);
      setActiveResponseId(null);
      abortRef.current = null;
    }
  }

  return (
    <div className="aae-workspace">
      <header className="aae-workspace-toolbar">
        <h1>Analytics Workspace</h1>
        <div className="aae-workspace-controls">
          <span className="aae-workspace-engine">
            <Database size={16} /> {warehouseStatus?.default_engine === "duckdb" ? "DuckDB" : "SQLite"}
          </span>
          <ProviderSwitcher enabled={useLlm} onEnabledChange={onUseLlmChange} disabled={sending} />
          <div role="group" aria-label="Research mode" className="aae-workspace-mode">
            {(["fast", "deep", "deterministic"] as const).map((mode) => (
              <button key={mode} type="button" aria-pressed={researchMode === mode}
                disabled={(mode !== "deterministic" && !useLlm) || sending} onClick={() => setResearchMode(mode)}>
                {mode === "fast" ? "Fast" : mode === "deep" ? "Deep" : "Deterministic"}
              </button>
            ))}
          </div>
          <button
            type="button"
            aria-pressed={artifactsOpen}
            onClick={() => setArtifactsOpen((v) => !v)}
            className="rounded-lg border border-[var(--aae-border)] px-2.5 py-1 text-xs font-medium text-[var(--aae-text)] transition hover:bg-[var(--aae-accent-soft)]"
          >
            Artifacts{sessionArtifacts.length > 0 ? ` (${sessionArtifacts.length})` : ""}
          </button>
        </div>
      </header>

      {error ? <ErrorBanner message={error} /> : null}
      {storageError && <ErrorBanner message="Chat history exceeds local storage capacity or storage is unavailable. Export important artifacts before closing." />}

      <div className={`aae-workspace-body${artifactsOpen ? " has-artifacts" : ""}`}>
        <aside className="aae-workspace-library">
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
                className="aae-workspace-add"
              >
                <FileText size={23} /> <span>Add dataset</span> <Upload size={17} />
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

          <section className="aae-workspace-chats">
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--aae-muted)]">
                Chats
              </h3>
              <button
                type="button"
                aria-label="New chat"
                onClick={handleNewChat}
                className="aae-workspace-new-chat"
              >
                <Plus className="h-4 w-4" /> <span>New chat</span>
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
                      className={`aae-workspace-chat-row min-w-0 flex-1 truncate transition ${
                        active
                          ? "bg-white/10 font-medium text-[var(--aae-text)]"
                          : "text-[var(--aae-muted)] hover:bg-white/5 hover:text-[var(--aae-text)]"
                      }`}
                    >
                      <MessageSquare size={16} className="shrink-0" /><span className="truncate">{s.title}</span>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete chat ${s.title}`}
                      onClick={() => void handleDeleteChat(s.id)}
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

        <section className="aae-workspace-conversation">
          {activeSession?.messages.length ? (
            <div className="aae-workspace-thread-header">
              <h2>{activeSession.title}</h2>
              {activeDataset && <span>{activeDataset.name}</span>}
            </div>
          ) : null}
          <div ref={messageListRef} className="aae-workspace-messages">
            {activeSession && activeSession.messages.length === 0 ? (
              <div className="aae-workspace-welcome">
                <img src={workspacePrism} alt="" aria-hidden="true" className="aae-workspace-prism" />
                <h2>What would you like to explore?</h2>
                <p>{activeDataset ? `Explore insights in ${activeDataset.name}.` : "Upload a dataset to begin your analysis."}</p>
                {!activeDataset && <div className={`aae-workspace-upload ${dragging ? "is-dragging" : ""}`}
                  onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => { e.preventDefault(); setDragging(false); handleUploadFiles(e.dataTransfer.files); }}>
                  <Upload size={28} aria-hidden="true" />
                  <strong>Upload dataset</strong>
                  <span>CSV, Excel or Parquet</span>
                  <button type="button" onClick={() => fileInputRef.current?.click()}>Browse files</button>
                </div>}
                <div className="aae-workspace-suggestions">
                  {[
                    { icon: ShieldCheck, label: "Explore data quality", question: "Identify potential data quality issues and anomalies." },
                    { icon: Users, label: "Compare experiment groups", question: "Compare experiment groups and evaluate the evidence for differences." },
                    { icon: Sparkles, label: "Discover patterns", question: "What interesting patterns and hypotheses can you identify in this dataset?" },
                  ].map(({ icon: Icon, label, question }) => (
                    <button key={label} type="button" onClick={() => activeDataset?.file ? void handleSend(question) : fileInputRef.current?.click()}>
                      <Icon size={19} aria-hidden="true" /><span>{label}</span>
                      {!activeDataset && <small>Requires data</small>}
                      <ArrowRight size={17} className="aae-suggestion-arrow" aria-hidden="true" />
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {activeSession?.messages.map((msg) => (
              <div key={msg.id} className="space-y-2.5">
                {msg.role === "user" ? (
                  <div className="aae-rich-user ml-auto max-w-[85%]">
                    {msg.content}
                  </div>
                ) : (
                  <>
                    <RichAgentMessage message={msg} dark={dark}
                      active={sending && msg.id === activeResponseId}
                      onRetry={!sending && activeDataset?.file && activeSession.datasetId === activeDataset.id &&
                        msg.id === activeSession.messages.at(-1)?.id && activeSession.messages.at(-2)?.role === "user"
                        ? () => void handleSend(activeSession.messages.at(-2)!.content) : undefined}
                    />
                    {(msg.timeline?.length ?? msg.meta?.timeline?.length ?? 0) > 0 && (
                      <ResearchTimeline steps={msg.timeline ?? msg.meta?.timeline ?? []} />
                    )}
                  </>
                )}
              </div>
            ))}
            {activeSession?.conversationId && knowledgeScope && (
              <BusinessKnowledgePanel key={knowledgeScope} conversationId={activeSession.conversationId}
                scope={knowledgeScope} preview={knowledgePreview} disabled={sending} />
            )}
          </div>

          <form
            className="aae-workspace-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
          >
            <button type="button" className="aae-workspace-attach" aria-label="Attach dataset" onClick={() => fileInputRef.current?.click()}><Paperclip size={20} /></button>
            <input
              type="text"
              aria-label="Ask anything about your data"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask anything about your data..."
              className="w-full bg-transparent px-2 text-sm text-[var(--aae-text)] placeholder:text-[var(--aae-muted)] focus:outline-none"
            />
            <span className="aae-workspace-composer-mode">
              <Zap size={13} />{" "}
              {researchMode === "deterministic"
                ? "Deterministic"
                : !useLlm
                  ? "Deterministic"
                  : researchMode === "fast"
                    ? "Fast"
                    : "Deep"}
            </span>
            <button
              type={sending ? "button" : "submit"}
              onClick={sending ? () => abortRef.current?.abort() : undefined}
              disabled={!sending && !input.trim()}
              aria-label={sending ? "Stop response" : "Send message"}
              className="aae-workspace-send"
            >
              {sending ? (
                <Square className="h-4 w-4" />
              ) : (
                <ArrowUp className="h-4 w-4" />
              )}
            </button>
          </form>
        </section>

        {artifactsOpen && (
          <div className="aae-workspace-artifacts">
            <ArtifactsPanel
              artifacts={sessionArtifacts}
              dark={dark}
              onClose={() => setArtifactsOpen(false)}
              onRequestEdit={(art) =>
                setInput(`Update ${art.kind === "dashboard" ? "dashboard" : art.kind === "report" ? "report" : "artifact"} "${art.title}" (id: ${art.id}): `)
              }
            />
          </div>
        )}
      </div>
    </div>
  );
}

