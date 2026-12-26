export interface PlotlyFigure {
  data: Array<Record<string, unknown>>;
  layout?: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  version: string;
}

export interface SummaryUsage {
  provider: string;
  model: string;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
}

export interface SummaryResult {
  text: string;
  used_fallback: boolean;
  fallback_reason: string | null;
  usage: SummaryUsage;
}

export interface SqlDatabaseItem {
  alias: string;
}

export interface SqlDatabasesResponse {
  databases: SqlDatabaseItem[];
}

export interface SqlQueryResponse {
  dialect: string;
  columns: string[];
  rows: Array<Array<string | number | boolean | null>>;
  row_count: number;
  truncated: boolean;
  elapsed_ms: number;
}

export interface NumericStats {
  min: number | null;
  max: number | null;
  mean: number | null;
  median: number | null;
  std: number | null;
}

export interface ColumnProfile {
  name: string;
  dtype: string;
  missing_count: number;
  missing_ratio: number;
  unique_count: number;
  numeric_stats: NumericStats | null;
}

export interface QualityIssue {
  code: string;
  severity: string;
  message: string;
  column: string | null;
}

export interface ProfileResponse {
  info: {
    rows: number;
    columns: number;
    source_name: string;
  };
  columns: ColumnProfile[];
  duplicate_rows: number;
  issues: QualityIssue[];
  summary?: SummaryResult;
  charts?: {
    missingness?: PlotlyFigure;
  };
}

export interface ValidationViolation {
  code: string;
  column: string | null;
  message: string;
  count: number;
  samples: Array<string | number | boolean | null>;
}

export interface ValidationResponse {
  schema_name: string;
  source_name: string;
  is_valid: boolean;
  total_rows: number;
  checked_columns: number;
  violation_count: number;
  violations: ValidationViolation[];
}

export interface SRMGroup {
  group: string;
  count: number;
  share: number;
}

export interface SRMResult {
  status: string;
  is_borderline: boolean;
  is_mismatch: boolean;
  chi_square: number | null;
  p_value: number | null;
  expected_ratio: number[];
  groups: SRMGroup[];
}

export interface ProportionTestResult {
  metric: string;
  control_group: string;
  treatment_group: string;
  control_size: number;
  treatment_size: number;
  control_rate: number | null;
  treatment_rate: number | null;
  absolute_diff: number | null;
  relative_diff: number | null;
  z_stat: number | null;
  p_value: number | null;
  adjusted_p_value: number | null;
  significant: boolean;
  flags: string[];
}

export interface ContinuousTestResult {
  metric: string;
  control_group: string;
  treatment_group: string;
  control_size: number;
  treatment_size: number;
  control_median: number | null;
  treatment_median: number | null;
  control_mean: number | null;
  treatment_mean: number | null;
  u_stat: number | null;
  z_stat: number | null;
  p_value: number | null;
  adjusted_p_value: number | null;
  significant: boolean;
  outlier_count: number;
  outlier_max: number | null;
  flags: string[];
}

export interface ABResponse {
  source_name: string;
  group_column: string;
  control_group: string;
  treatment_group: string;
  alpha: number;
  correction_method: string;
  flags: string[];
  srm: SRMResult;
  proportion_tests: ProportionTestResult[];
  continuous_tests: ContinuousTestResult[];
  summary?: SummaryResult;
  charts?: {
    srm?: PlotlyFigure;
    proportions?: PlotlyFigure;
  };
}

export interface RetentionWindow {
  label: string;
  cohort_size: number;
  retained_count: number;
  rate: number | null;
}

export interface CohortRetention {
  cohort_key: string;
  cohort_size: number;
  is_empty: boolean;
  windows: RetentionWindow[];
}

export interface RetentionResponse {
  source_name: string;
  total_users: number;
  overall_windows: RetentionWindow[];
  cohorts: CohortRetention[];
  summary?: SummaryResult;
  charts?: {
    retention?: PlotlyFigure;
  };
}

export interface AutonomousQualityFinding {
  code: string;
  severity: "low" | "medium" | "high";
  column: string | null;
  message: string;
  metric_value: number | null;
}

export interface AutonomousAnomalyFinding {
  column: string;
  total_numeric: number;
  iqr_outlier_count: number;
  iqr_outlier_ratio: number | null;
  zscore_outlier_count: number;
  lower_fence: number | null;
  upper_fence: number | null;
  mean: number | null;
  std: number | null;
  sample_values: number[];
  severity: "low" | "medium" | "high";
}

export interface AutonomousCorrelationFinding {
  column_a: string;
  column_b: string;
  pearson_r: number | null;
  sample_size: number;
  strength: "moderate" | "strong";
}

export interface AutonomousRecommendedTest {
  test_id: string;
  name: string;
  priority: number;
  status: "executed" | "recommended";
  rationale: string;
  columns: string[];
}

export interface AutonomousResponse {
  source_name: string;
  question: string | null;
  rows: number;
  columns: number;
  duplicate_rows: number;
  numeric_columns: string[];
  categorical_columns: string[];
  binary_columns: string[];
  quality_findings: AutonomousQualityFinding[];
  anomalies: AutonomousAnomalyFinding[];
  correlations: AutonomousCorrelationFinding[];
  selected_tests: AutonomousRecommendedTest[];
  ab_report: ABResponse | null;
  retention_report: RetentionResponse | null;
  execution_notes: string[];
  summary?: SummaryResult;
}

export interface ChatToolCall {
  tool: string;
  status: string;
  summary: string;
}

export interface ChatChartItem {
  id: string;
  title: string;
  figure: PlotlyFigure;
}

export interface ChatStreamMeta {
  source_name: string | null;
  rows: number | null;
  columns: number | null;
  used_fallback: boolean;
  fallback_reason: string | null;
  provider: string;
  model: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  tools?: ChatToolCall[];
  charts?: ChatChartItem[];
  meta?: ChatStreamMeta;
}

export interface ChatResponse extends ChatStreamMeta {
  reply: string;
  tools: ChatToolCall[];
  charts: ChatChartItem[];
}

export interface AgentPhaseEvent {
  stage: string;
  elapsed_ms: number;
  previous_stage_ms: number;
}

export interface AgentPlanEvent {
  mode: string;
  iterations: number;
  retries: number;
  tool_calls_used: number;
}

export interface AgentValidationCheck {
  name: string;
  status: "ok" | "warn" | "error";
  message: string;
}

export interface AgentEvidenceRef {
  id: string;
  label: string;
  value: unknown;
  display: string;
  source: string;
}

export interface AgentDiagnosticItem {
  claim: string;
  reason: string;
  expected?: string | null;
  category?: "factual_claim" | "hypothesis" | "recommendation";
}

export type ResearchMode = "fast" | "deep" | "deterministic";

export type ChartSpecType =
  | "line"
  | "bar"
  | "grouped_bar"
  | "stacked_bar"
  | "scatter"
  | "histogram"
  | "box"
  | "heatmap"
  | "funnel";

export interface ChartSpec {
  chart_type: ChartSpecType;
  data_ref: string;
  title: string;
  subtitle?: string;
  x_field?: string | null;
  y_fields?: string[];
  group_field?: string | null;
  sort_by?: string | null;
  sort_order?: "asc" | "desc" | "none";
  number_format?: "number" | "integer" | "percent" | "currency" | "auto";
  color_scheme?: string;
  x_label?: string;
  y_label?: string;
  legend_visible?: boolean;
  annotations?: Array<Record<string, unknown>>;
  statistical_highlights?: string[];
  rationale?: string;
  interactive?: boolean;
  target_artifact_id?: string | null;
}

export interface ArtifactTableData {
  columns: string[];
  rows: Array<Array<string | number | boolean | null>>;
  row_count: number;
  truncated?: boolean;
}

export interface DashboardTile {
  id: string;
  kind: "metric" | "chart" | "table";
  span: 1 | 2;
  title: string;
  source_step_id: string;
  data_ref: string;
  evidence_ids: string[];
  snapshot_rows?: number;
  display?: string;
  metric?: string | null;
  group?: string | null;
  unit?: string | null;
  conditions?: string | null;
  figure?: PlotlyFigure;
  chart_spec?: ChartSpec;
  table_data?: ArtifactTableData;
}

export interface DashboardData {
  title: string;
  dataset?: string | null;
  dataset_fingerprint?: string | null;
  execution_id?: string | null;
  tiles: DashboardTile[];
}

export interface ReportEvidence {
  id: string;
  label: string;
  display: string;
  source: string;
  source_step_id: string;
  conditions?: string | null;
  metric?: string | null;
  group?: string | null;
  unit?: string | null;
}

export interface AnalyticalReport {
  title: string;
  dataset?: string | null;
  dataset_fingerprint?: string | null;
  execution_id: string;
  sections: {
    kind: "executive" | "findings" | "hypotheses" | "recommendations" | "limitations";
    heading: string;
    evidence: ReportEvidence[];
    commentary: string;
  }[];
  checked_hypotheses: {
    text: string;
    status: "criterion_met" | "criterion_not_met";
    criterion?: Record<string, unknown>;
    evidence_ids: string[];
  }[];
  visuals?: DashboardData | null;
}

export interface ArtifactVersion {
  version: number;
  created_at: number;
  change_note: string;
  figure?: PlotlyFigure | null;
  dashboard?: DashboardData;
  report?: AnalyticalReport;
  client_supplied?: boolean;
  spec?: ChartSpec | null;
  table_data?: ArtifactTableData | null;
  sql?: string | null;
  markdown?: string | null;
  rationale?: string;
  statistical_highlights?: string[];
  source_step_id?: string | null;
  execution_id?: string | null;
  dataset?: string | null;
  dataset_fingerprint?: string | null;
  research_scope?: string | null;
  verified?: boolean;
  validation_issues?: string[];
}

export type ArtifactKind = "chart" | "table" | "sql" | "report" | "dashboard";

export interface ArtifactRecord {
  id: string;
  kind: ArtifactKind;
  title: string;
  dataset?: string | null;
  dataset_fingerprint?: string | null;
  current_version: number;
  versions: ArtifactVersion[];
}

export interface ResearchTimelineStep {
  step_id: string;
  index: number;
  action: string;
  tool?: string | null;
  params?: Record<string, unknown> | null;
  status:
    | "running"
    | "ok"
    | "warn"
    | "error"
    | "reused"
    | "verified_claim"
    | "incomplete_research"
    | "rejected_claim"
    | string;
  duration_ms: number;
  plan_duration_ms?: number | null;
  exec_duration_ms?: number | null;
  summary: string;
  goal?: string;
  hypothesis?: string;
  rationale?: string;
  evidence_check?: string;
  plan_revision?: string;
  sql?: string | null;
  warnings?: string[];
  result_preview?: unknown;
  reused?: boolean;
  source_step_id?: string | null;
  completed_parts?: string[];
  remaining_parts?: string[];
  limitations?: string[];
  verified?: boolean;
}

export interface AgentMessageMeta extends ChatStreamMeta {
  knowledge_scope?: string | null;
  response_mode?: "full" | "compact" | "clarification";
  research_mode?: ResearchMode;
  plan_mode?: string;
  synthesis_mode?: string;
  dataset_fingerprint?: string | null;
  full_reply?: string;
  cached_tools?: string[];
  validation_ok?: boolean;
  verified?: boolean;
  partial_preserved?: boolean;
  diagnostics?: AgentDiagnosticItem[];
  has_hypotheses?: boolean;
  has_recommendations?: boolean;
  elapsed_ms?: number;
  timeline?: ResearchTimelineStep[];
  artifacts?: ArtifactRecord[];
  artifact_warnings?: string[];
}

export interface AgentChatMessage extends Omit<ChatMessage, "meta"> {
  plan?: AgentPlanEvent;
  phases?: AgentPhaseEvent[];
  timeline?: ResearchTimelineStep[];
  artifacts?: ArtifactRecord[];
  interrupted?: boolean;
  preliminary?: boolean;
  errorMessage?: string;
  validation?: AgentValidationCheck[];
  evidence?: AgentEvidenceRef[];
  meta?: AgentMessageMeta;
}

export interface LLMProviderCapabilities {
  streaming: boolean;
  model_listing: boolean;
  tool_calling: boolean;
  json_mode: boolean;
  is_local: boolean;
  requires_api_key: boolean;
  supports_custom_endpoint: boolean;
  max_context_tokens?: number | null;
}

export interface LLMProviderInfo {
  id: string;
  display_name: string;
  is_external: boolean;
  default_url: string;
  endpoint: string;
  model: string;
  api_key_configured: boolean;
  capabilities: LLMProviderCapabilities;
  description: string;
  allowed_endpoints: string[];
}

export interface LLMProvidersResponse {
  active_provider: string;
  active_model: string;
  allow_external: boolean;
  providers: LLMProviderInfo[];
}

export interface LLMSettingsResponse {
  active_provider: string;
  active_model: string;
  endpoints: Record<string, string>;
  models: Record<string, string>;
  allow_external: boolean;
  fast_budget_s: number;
  deep_budget_s: number;
  timeout_s: number;
  max_output_tokens: number | null;
  max_tokens_per_request: number | null;
  max_cost_usd_per_request: number | null;
  allowed_endpoints: string[];
  api_key_configured: Record<string, boolean>;
  external_data_policy: {
    transmitted: string[];
    excluded: string[];
  };
}

export interface LLMSettingsUpdatePayload {
  active_provider?: string;
  active_model?: string;
  provider_id?: string;
  endpoint?: string;
  api_key?: string;
  clear_api_key?: boolean;
  allow_external?: boolean;
  fast_budget_s?: number;
  deep_budget_s?: number;
  timeout_s?: number;
  max_output_tokens?: number | null;
  max_tokens_per_request?: number | null;
  max_cost_usd_per_request?: number | null;
}

export interface LLMConnectionTestResponse {
  ok: boolean;
  provider: string;
  model: string;
  status: string;
  latency_ms: number;
  models: string[];
  error_code: string | null;
  message: string;
}

export interface LLMModelItem {
  id: string;
  name: string;
  context_length: number | null;
}

export interface LLMUsageSummary {
  total_records: number;
  llm_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  estimated_cost_usd: number | null;
  cost_known: boolean;
  recent: Array<{
    provider: string;
    model: string;
    latency_ms: number;
    ttft_ms: number | null;
    input_tokens: number | null;
    output_tokens: number | null;
    total_tokens: number | null;
    estimated_cost_usd: number | null;
    cost_known: boolean;
    usage_known: boolean;
    llm_calls: number;
    fallback_reason: string | null;
    synthesis_mode: string | null;
    verified: boolean | null;
  }>;
}
