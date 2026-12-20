import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  User,
  Wrench,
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

const STORAGE_KEY = "aae-chat-history-v1";
const MAX_STORED_MESSAGES = 40;

const STARTER_PROMPTS = [
  "Summarize data quality and key anomalies",
  "Compare A/B groups and check SRM",
  "Какая группа показала лучший retention?",
  "Есть ли корреляции и выбросы в данных?",
];

function loadChatHistory(): AgentChatMessage[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is AgentChatMessage =>
          Boolean(item) &&
          typeof item === "object" &&
          (item as AgentChatMessage).role !== undefined &&
          typeof (item as AgentChatMessage).content === "string",
      )
      .slice(-MAX_STORED_MESSAGES);
  } catch {
    return [];
  }
}

function saveChatHistory(messages: AgentChatMessage[]): void {
  try {
    const slim = messages.slice(-MAX_STORED_MESSAGES).map((m) => ({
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
    }));
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(slim));
  } catch {
    // ignore storage quota errors
  }
}

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function renderInlineMarkdown(text: string) {
  const lines = text.split("\n");
  return lines.map((line, lineIdx) => {
    const segments = line.split(/(\*\*[^*]+\*\*)/g);
    return (
      <p key={`line-${lineIdx}`} className={lineIdx > 0 ? "mt-1.5" : undefined}>
        {segments.map((seg, segIdx) =>
          seg.startsWith("**") && seg.endsWith("**") && seg.length > 4 ? (
            <strong
              key={`seg-${segIdx}`}
              className="font-semibold text-[var(--aae-text)]"
            >
              {seg.slice(2, -2)}
            </strong>
          ) : (
            <span key={`seg-${segIdx}`}>{seg}</span>
          ),
        )}
      </p>
    );
  });
}

export interface AiAnalystViewProps {
  file: File | null;
  sheet: string;
  dark: boolean;
  useLlm: boolean;
  onUseLlmChange: (next: boolean) => void;
}

export function AiAnalystView({
  file,
  sheet,
  dark,
  useLlm,
  onUseLlmChange,
}: AiAnalystViewProps) {
  const [messages, setMessages] = useState<AgentChatMessage[]>(() =>
    loadChatHistory(),
  );
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastMeta, setLastMeta] = useState<AgentMessageMeta | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    saveChatHistory(messages);
  }, [messages]);

  useEffect(() => {
    if (typeof endRef.current?.scrollIntoView === "function") {
      endRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages, streaming]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleClear = () => {
    abortRef.current?.abort();
    setStreaming(false);
    setError(null);
    setLastMeta(null);
    setMessages([]);
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    // Keep sending disabled until the aborted stream unwinds.
  };

  const sendMessage = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || streaming) return;
    if (!file) {
      setError(
        "Upload a CSV or XLSX dataset above to start chatting with AI Analyst.",
      );
      return;
    }

    setError(null);
    setDraft("");
    const userMsg: AgentChatMessage = {
      id: makeId("user"),
      role: "user",
      content: text,
      createdAt: new Date().toISOString(),
    };
    const assistantId = makeId("asst");
    const assistantPlaceholder: AgentChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
      tools: [],
      validation: [],
      evidence: [],
      charts: [],
    };

    const priorHistory = messages.slice(-20).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAgent(
        {
          file,
          message: text,
          history: priorHistory,
          sheet,
          useLlm,
        },
        {
          onPhase: (phase) => {
            setMessages((prev) => prev.map((m) => m.id === assistantId
              ? { ...m, phases: [...(m.phases ?? []), phase] } : m));
          },
          onPlan: (plan: AgentPlanEvent) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, plan } : m)),
            );
          },
          onTool: (tool: ChatToolCall) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, tools: [...(m.tools ?? []), tool] }
                  : m,
              ),
            );
          },
          onValidation: (check: AgentValidationCheck) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, validation: [...(m.validation ?? []), check] }
                  : m,
              ),
            );
          },
          onChart: (chart: ChatChartItem) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, charts: [...(m.charts ?? []), chart] }
                  : m,
              ),
            );
          },
          onEvidence: (items: AgentEvidenceRef[]) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, evidence: items } : m,
              ),
            );
          },
          onToken: (piece: string) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, content: `${m.content}${piece}` }
                  : m,
              ),
            );
          },
          onDone: (meta: AgentMessageMeta) => {
            setLastMeta(meta);
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, meta } : m)),
            );
          },
        },
        controller.signal,
      );
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setMessages((prev) => prev.map((m) => m.id === assistantId
          ? { ...m, interrupted: true } : m));
        return;
      }
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      setMessages((prev) =>
        prev.map((m) => m.id === assistantId ? { ...m, interrupted: true } : m),
      );
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setStreaming(false);
      }
    }
  };

  return (
    <section className="space-y-4">
      <div className="aae-glass flex flex-wrap items-center justify-between gap-3 rounded-2xl p-5">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-[var(--aae-text)]">
              AI Analyst
            </h1>
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--aae-border)] bg-[var(--aae-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--aae-text-muted)]">
              <Sparkles className="h-3 w-3 text-[var(--aae-accent)]" />
              {lastMeta && !lastMeta.used_fallback
                ? `Local LLM · ${lastMeta.provider}`
                : "Agentic · Evidence-verified"}
            </span>
          </div>
          <p className="text-sm text-[var(--aae-text-muted)]">
            {file
              ? `Dataset: ${file.name}${lastMeta?.rows != null ? ` · ${lastMeta.rows.toLocaleString()} rows · ${lastMeta.columns ?? 0} cols` : ""}`
              : "Attach a CSV or XLSX file above to ask follow-up questions."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-1.5 text-xs font-medium text-[var(--aae-text)]">
            <input
              type="checkbox"
              checked={useLlm}
              onChange={(e) => onUseLlmChange(e.target.checked)}
              className="accent-[var(--aae-accent)]"
            />
            Local LLM (Ollama)
          </label>
          <AgentRuntimeStatus enabled={useLlm} />
          <button
            type="button"
            onClick={handleClear}
            disabled={messages.length === 0 && !streaming}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-1.5 text-xs font-medium text-[var(--aae-text-muted)] hover:text-[var(--aae-text)] disabled:opacity-40"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear chat
          </button>
        </div>
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="aae-glass flex min-h-[420px] flex-col rounded-2xl p-4 sm:p-5">
        <div className="flex-1 space-y-4 overflow-y-auto pb-4">
          {messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-4 py-12 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-[var(--aae-border)] bg-[var(--aae-bg)]">
                <Bot className="h-6 w-6 text-[var(--aae-accent)]" />
              </div>
              <div className="max-w-md space-y-1">
                <h2 className="text-base font-semibold text-[var(--aae-text)]">
                  Ask anything about your dataset
                </h2>
                <p className="text-sm text-[var(--aae-text-muted)]">
                  The bounded LangGraph agent validates tool parameters, verifies
                  statistics, and attaches Evidence References for every metric.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2 pt-2">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => void sendMessage(prompt)}
                    className="rounded-full border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3 py-1.5 text-xs font-medium text-[var(--aae-text)] transition hover:border-[var(--aae-accent)]"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.role === "user";
              const hasWarn = msg.validation?.some((c) => c.status === "warn");
              const hasErr = msg.validation?.some((c) => c.status === "error");
              return (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser ? (
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)]">
                      <Bot className="h-4 w-4 text-[var(--aae-accent)]" />
                    </div>
                  ) : null}

                  <div
                    className={`max-w-[90%] space-y-3 rounded-2xl px-4 py-3 text-sm sm:max-w-[82%] ${
                      isUser
                        ? "bg-[var(--aae-accent)] text-white"
                        : "border border-[var(--aae-border)] bg-[var(--aae-bg)] text-[var(--aae-text)]"
                    }`}
                  >
                    {!isUser &&
                    ((msg.tools && msg.tools.length > 0) ||
                      (msg.validation && msg.validation.length > 0)) ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {(msg.tools ?? []).map((tool, idx) => (
                          <span
                            key={`${msg.id}-tool-${idx}`}
                            title={tool.summary}
                            className="inline-flex items-center gap-1 rounded-full border border-[var(--aae-border)] px-2 py-0.5 text-[11px] font-medium text-[var(--aae-text-muted)]"
                          >
                            <Wrench className="h-3 w-3 text-[var(--aae-accent)]" />
                            {tool.tool}
                          </span>
                        ))}
                        {msg.validation && msg.validation.length > 0 ? (
                          <span
                            title={msg.validation
                              .map((c) => `${c.name}: ${c.message}`)
                              .join("\n")}
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                              hasErr
                                ? "border-red-500/40 text-red-400"
                                : hasWarn
                                  ? "border-amber-500/40 text-amber-400"
                                  : "border-emerald-500/40 text-emerald-400"
                            }`}
                          >
                            {hasErr || hasWarn ? (
                              <AlertTriangle className="h-3 w-3" />
                            ) : (
                              <CheckCircle2 className="h-3 w-3" />
                            )}
                            {hasErr
                              ? "Validation error"
                              : hasWarn
                                ? "Checks passed (warn)"
                                : "Verified"}
                          </span>
                        ) : null}
                      </div>
                    ) : null}

                    <div className="leading-relaxed">
                      {msg.content ? (
                        isUser ? (
                          <p>{msg.content}</p>
                        ) : (
                          renderInlineMarkdown(msg.content)
                        )
                      ) : (
                        null
                      )}
                    </div>

                    {!isUser && msg.charts && msg.charts.length > 0 ? (
                      <div className="grid gap-3 pt-1">
                        {msg.charts.map((chart) => (
                          <div
                            key={`${msg.id}-${chart.id}`}
                            className="rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-3"
                          >
                            <p className="mb-1 text-xs font-medium text-[var(--aae-text-muted)]">
                              {chart.title}
                            </p>
                            <PlotlyChart
                              figure={chart.figure}
                              dark={dark}
                              height={250}
                            />
                          </div>
                        ))}
                      </div>
                    ) : null}

                    {!isUser && msg.evidence && msg.evidence.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5 border-t border-[var(--aae-border)] pt-2">
                        {msg.evidence.slice(0, 8).map((ev) => (
                          <span
                            key={`${msg.id}-${ev.id}`}
                            title={`${ev.id} · source: ${ev.source}`}
                            className="inline-flex items-center gap-1 rounded-md border border-[var(--aae-border)] bg-[var(--aae-surface)] px-2 py-0.5 text-[11px] text-[var(--aae-text-muted)]"
                          >
                            <ShieldCheck className="h-3 w-3 text-[var(--aae-accent)]" />
                            <span>{ev.label}:</span>
                            <strong className="font-semibold text-[var(--aae-text)]">
                              {ev.display}
                            </strong>
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {!isUser ? (
                      <AgentProgress message={msg} active={streaming && msg.id === messages[messages.length - 1]?.id} />
                    ) : null}
                  </div>

                  {isUser ? (
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)]">
                      <User className="h-4 w-4 text-[var(--aae-text-muted)]" />
                    </div>
                  ) : null}
                </div>
              );
            })
          )}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendMessage(draft);
          }}
          className="flex items-center gap-2 border-t border-[var(--aae-border)] pt-3"
        >
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask anything about your dataset..."
            aria-label="Chat message"
            maxLength={1000}
            className="flex-1 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)] px-3.5 py-2.5 text-sm text-[var(--aae-text)] placeholder:text-[var(--aae-text-muted)] focus:border-[var(--aae-accent)] focus:outline-none"
          />
          {streaming ? (
            <button
              type="button"
              onClick={handleStop}
              aria-label="Stop response"
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--aae-border)] bg-[var(--aae-bg)] px-4 py-2.5 text-sm font-medium text-[var(--aae-text)]"
            >
              <Square className="h-3.5 w-3.5" />
              Stop
            </button>
          ) : (
            <button
              type="submit"
              disabled={!draft.trim()}
              aria-label="Send message"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--aae-accent)] px-4 py-2.5 text-sm font-medium text-white disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              Send
            </button>
          )}
        </form>
      </div>
    </section>
  );
}
