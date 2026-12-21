import type {
  ABResponse,
  AgentDiagnosticItem,
  AgentEvidenceRef,
  AgentMessageMeta,
  AgentPlanEvent,
  AgentPhaseEvent,
  AgentValidationCheck,
  ArtifactRecord,
  AutonomousResponse,
  ChatChartItem,
  ChatStreamMeta,
  ChatToolCall,
  HealthResponse,
  ProfileResponse,
  ResearchMode,
  ResearchTimelineStep,
  RetentionResponse,
  SqlDatabasesResponse,
  SqlQueryResponse,
  ValidationResponse,
} from "../types/api";

async function handleJsonResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep default message
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/health");
  return handleJsonResponse<HealthResponse>(res);
}

export async function fetchSqlDatabases(): Promise<SqlDatabasesResponse> {
  const res = await fetch("/api/v1/sql/databases");
  return handleJsonResponse<SqlDatabasesResponse>(res);
}

export async function runSqlQuery(
  dbAlias: string,
  query: string,
  maxRows = 100,
): Promise<SqlQueryResponse> {
  const res = await fetch("/api/v1/sql", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      db_alias: dbAlias,
      query,
      max_rows: maxRows,
    }),
  });
  return handleJsonResponse<SqlQueryResponse>(res);
}

export async function runProfile(
  file: File,
  sheet?: string,
  summarize = false,
): Promise<ProfileResponse> {
  const form = new FormData();
  form.append("file", file);
  form.append("include_charts", "true");
  form.append("summarize", summarize ? "true" : "false");
  if (sheet?.trim()) form.append("sheet", sheet.trim());

  const res = await fetch("/api/v1/profile", { method: "POST", body: form });
  return handleJsonResponse<ProfileResponse>(res);
}

export async function runValidate(
  file: File,
  schemaJson: string,
  sheet?: string,
): Promise<ValidationResponse> {
  const form = new FormData();
  form.append("file", file);
  form.append("schema_json", schemaJson);
  if (sheet?.trim()) form.append("sheet", sheet.trim());

  const res = await fetch("/api/v1/validate", { method: "POST", body: form });
  return handleJsonResponse<ValidationResponse>(res);
}

export interface ABRequestParams {
  file: File;
  groupCol: string;
  control: string;
  treatment: string;
  propMetrics: string;
  contMetrics: string;
  alpha: string;
  correction: string;
  expectedRatio?: string;
  sheet?: string;
  summarize?: boolean;
}

export async function runABTest(params: ABRequestParams): Promise<ABResponse> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("group_col", params.groupCol.trim());
  form.append("control", params.control.trim());
  form.append("treatment", params.treatment.trim());
  if (params.propMetrics.trim()) form.append("prop_metrics", params.propMetrics.trim());
  if (params.contMetrics.trim()) form.append("cont_metrics", params.contMetrics.trim());
  if (params.expectedRatio?.trim()) {
    form.append("expected_ratio", params.expectedRatio.trim());
  }
  form.append("alpha", params.alpha.trim() || "0.05");
  form.append("correction", params.correction || "holm");
  form.append("include_charts", "true");
  form.append("summarize", params.summarize ? "true" : "false");
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());

  const res = await fetch("/api/v1/ab", { method: "POST", body: form });
  return handleJsonResponse<ABResponse>(res);
}

export interface RetentionRequestParams {
  file: File;
  flagCols: string;
  cohortCol?: string;
  sheet?: string;
  summarize?: boolean;
}

export async function runRetention(
  params: RetentionRequestParams,
): Promise<RetentionResponse> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("flag_cols", params.flagCols.trim());
  if (params.cohortCol?.trim()) form.append("cohort_col", params.cohortCol.trim());
  form.append("include_charts", "true");
  form.append("summarize", params.summarize ? "true" : "false");
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());

  const res = await fetch("/api/v1/retention", { method: "POST", body: form });
  return handleJsonResponse<RetentionResponse>(res);
}

export interface AutonomousRequestParams {
  file: File;
  question?: string;
  sheet?: string;
  summarize?: boolean;
}

export async function runAutonomous(
  params: AutonomousRequestParams,
): Promise<AutonomousResponse> {
  const form = new FormData();
  form.append("file", params.file);
  if (params.question?.trim()) form.append("question", params.question.trim());
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());
  form.append("summarize", params.summarize ? "true" : "false");

  const res = await fetch("/api/v1/autonomous", { method: "POST", body: form });
  return handleJsonResponse<AutonomousResponse>(res);
}

export interface ChatRequestParams {
  conversationId?: string;
  file: File;
  extraFiles?: File[];
  message: string;
  history: Array<{ role: "user" | "assistant"; content: string }>;
  sheet?: string;
  useLlm?: boolean;
  researchMode?: ResearchMode;
  activeArtifacts?: ArtifactRecord[];
}

export interface ChatStreamHandlers {
  onTool?: (tool: ChatToolCall) => void;
  onChart?: (chart: ChatChartItem) => void;
  onToken?: (text: string) => void;
  onDone?: (meta: ChatStreamMeta) => void;
}

export async function streamChat(
  params: ChatRequestParams,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("message", params.message);
  form.append("history_json", JSON.stringify(params.history.slice(-20)));
  form.append("use_llm", params.useLlm ? "true" : "false");
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());

  const res = await fetch("/api/v1/chat/stream", {
    method: "POST",
    body: form,
    signal,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep default message
    }
    throw new Error(detail);
  }

  if (!res.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatch = (rawBlock: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of rawBlock.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const payload = JSON.parse(dataLines.join("\n")) as unknown;
    if (eventName === "tool") handlers.onTool?.(payload as ChatToolCall);
    else if (eventName === "chart") handlers.onChart?.(payload as ChatChartItem);
    else if (eventName === "token") {
      handlers.onToken?.((payload as { text?: string }).text ?? "");
    } else if (eventName === "done") {
      handlers.onDone?.(payload as ChatStreamMeta);
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let splitIdx = buffer.indexOf("\n\n");
    while (splitIdx !== -1) {
      const block = buffer.slice(0, splitIdx).trim();
      buffer = buffer.slice(splitIdx + 2);
      if (block) dispatch(block);
      splitIdx = buffer.indexOf("\n\n");
    }
  }
  const trailing = buffer.trim();
  if (trailing) dispatch(trailing);
}

export interface AgentStreamHandlers {
  onPhase?: (phase: AgentPhaseEvent) => void;
  onPlan?: (plan: AgentPlanEvent) => void;
  onTool?: (tool: ChatToolCall) => void;
  onTimelineStep?: (step: ResearchTimelineStep) => void;
  onArtifact?: (artifact: ArtifactRecord) => void;
  onValidation?: (check: AgentValidationCheck) => void;
  onChart?: (chart: ChatChartItem) => void;
  onEvidence?: (items: AgentEvidenceRef[]) => void;
  onToken?: (text: string) => void;
  onReplace?: (payload: {
    text: string;
    verified?: boolean;
    preliminary?: boolean;
    fallback_reason?: string | null;
    partial_preserved?: boolean;
    diagnostics?: AgentDiagnosticItem[];
  }) => void;
  onDone?: (meta: AgentMessageMeta) => void;
}

export async function streamAgent(
  params: ChatRequestParams,
  handlers: AgentStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("message", params.message);
  form.append("history_json", JSON.stringify(params.history.slice(-20)));
  if (params.activeArtifacts && params.activeArtifacts.length > 0) {
    form.append(
      "active_artifacts_json",
      JSON.stringify(params.activeArtifacts.slice(-12).map((artifact) => {
        if (artifact.kind !== "dashboard") return artifact;
        const latest = artifact.versions.at(-1);
        return {
          ...artifact,
          versions: latest ? [{
            version: latest.version,
            dataset_fingerprint: latest.dataset_fingerprint,
            dashboard: { tiles: latest.dashboard?.tiles.map((tile) => ({
              kind: tile.kind, span: tile.span, data_ref: tile.data_ref,
            })) ?? [] },
          }] : [],
        };
      })),
    );
  }
  if (params.conversationId) form.append("conversation_id", params.conversationId);
  form.append("use_llm", params.useLlm ? "true" : "false");
  if (params.researchMode) form.append("research_mode", params.researchMode);
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());
  for (const extra of params.extraFiles ?? []) {
    form.append("extra_files", extra);
  }

  const res = await fetch("/api/v1/agent/stream", {
    method: "POST",
    body: form,
    signal,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep default message
    }
    throw new Error(detail);
  }

  if (!res.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finished = false;

  const dispatch = (rawBlock: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of rawBlock.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const payload = JSON.parse(dataLines.join("\n")) as unknown;
    if (eventName === "phase") handlers.onPhase?.(payload as AgentPhaseEvent);
    else if (eventName === "error") {
      throw new Error((payload as { message?: string }).message || "Agent analysis failed.");
    } else if (eventName === "plan") {
      handlers.onPlan?.(payload as AgentPlanEvent);
    } else if (eventName === "tool") {
      handlers.onTool?.(payload as ChatToolCall);
    } else if (eventName === "timeline_step") {
      handlers.onTimelineStep?.(payload as ResearchTimelineStep);
    } else if (eventName === "artifact") {
      handlers.onArtifact?.(payload as ArtifactRecord);
    } else if (eventName === "validation") {
      handlers.onValidation?.(payload as AgentValidationCheck);
    } else if (eventName === "chart") {
      handlers.onChart?.(payload as ChatChartItem);
    } else if (eventName === "evidence") {
      handlers.onEvidence?.(
        (payload as { items?: AgentEvidenceRef[] }).items ?? [],
      );
    } else if (eventName === "token") {
      handlers.onToken?.((payload as { text?: string }).text ?? "");
    } else if (eventName === "replace") {
      handlers.onReplace?.(payload as { text: string; verified?: boolean });
    } else if (eventName === "heartbeat") {
      // Keep-alive event from server during slow local model steps.
    } else if (eventName === "done") {
      finished = true;
      handlers.onDone?.(payload as AgentMessageMeta);
    }
  };

  try {
    while (!finished) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let splitIdx = buffer.indexOf("\n\n");
      while (splitIdx !== -1 && !finished) {
        const block = buffer.slice(0, splitIdx).trim();
        buffer = buffer.slice(splitIdx + 2);
        if (block) dispatch(block);
        splitIdx = buffer.indexOf("\n\n");
      }
    }
    if (!finished) {
      buffer += decoder.decode();
      if (buffer.trim()) dispatch(buffer.trim());
    }
    if (!finished) throw new Error("Agent connection closed before completion.");
  } finally {
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function fetchLLMProviders(): Promise<import("../types/api").LLMProvidersResponse> {
  const res = await fetch("/api/v1/llm/providers");
  return handleJsonResponse(res);
}

export async function fetchLLMSettings(): Promise<import("../types/api").LLMSettingsResponse> {
  const res = await fetch("/api/v1/llm/settings");
  return handleJsonResponse(res);
}

export async function updateLLMSettings(
  payload: import("../types/api").LLMSettingsUpdatePayload,
): Promise<import("../types/api").LLMSettingsResponse> {
  const res = await fetch("/api/v1/llm/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJsonResponse(res);
}

export async function testLLMConnection(payload: {
  provider_id?: string;
  model?: string;
  endpoint?: string;
  api_key?: string;
}): Promise<import("../types/api").LLMConnectionTestResponse> {
  const res = await fetch("/api/v1/llm/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJsonResponse(res);
}

export async function fetchLLMModels(providerId?: string): Promise<{
  provider: string;
  models: import("../types/api").LLMModelItem[];
  error: string | null;
}> {
  const query = providerId ? `?provider_id=${encodeURIComponent(providerId)}` : "";
  const res = await fetch(`/api/v1/llm/models${query}`);
  return handleJsonResponse(res);
}

export async function fetchLLMUsage(): Promise<import("../types/api").LLMUsageSummary> {
  const res = await fetch("/api/v1/llm/usage");
  return handleJsonResponse(res);
}
