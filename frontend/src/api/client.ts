import type {
  ABResponse,
  HealthResponse,
  ProfileResponse,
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
): Promise<import("../types/api").AutonomousResponse> {
  const form = new FormData();
  form.append("file", params.file);
  if (params.question?.trim()) form.append("question", params.question.trim());
  if (params.sheet?.trim()) form.append("sheet", params.sheet.trim());
  form.append("summarize", params.summarize ? "true" : "false");

  const res = await fetch("/api/v1/autonomous", { method: "POST", body: form });
  return handleJsonResponse<import("../types/api").AutonomousResponse>(res);
}
