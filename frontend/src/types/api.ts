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

export interface AgentMessageMeta extends ChatStreamMeta {
  response_mode?: "full" | "compact" | "clarification";
  full_reply?: string;
  cached_tools?: string[];
  validation_ok?: boolean;
  verified?: boolean;
  partial_preserved?: boolean;
  diagnostics?: AgentDiagnosticItem[];
  has_hypotheses?: boolean;
  has_recommendations?: boolean;
  elapsed_ms?: number;
}

export interface AgentChatMessage extends Omit<ChatMessage, "meta"> {
  plan?: AgentPlanEvent;
  phases?: AgentPhaseEvent[];
  interrupted?: boolean;
  preliminary?: boolean;
  errorMessage?: string;
  validation?: AgentValidationCheck[];
  evidence?: AgentEvidenceRef[];
  meta?: AgentMessageMeta;
}
