import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AutonomousAnalysisView } from "./AutonomousAnalysisView";
import type { AutonomousResponse } from "../types/api";
import { autonomousToMarkdown } from "../utils/export";

const SAMPLE_REPORT: AutonomousResponse = {
  source_name: "growth.csv",
  question: "Did conversion improve?",
  rows: 80,
  columns: 5,
  duplicate_rows: 0,
  numeric_columns: ["revenue"],
  categorical_columns: ["group"],
  binary_columns: ["converted"],
  quality_findings: [
    {
      code: "high_missingness",
      severity: "medium",
      column: "revenue",
      message: "Column 'revenue' is 10.0% missing.",
      metric_value: 0.1,
    },
  ],
  anomalies: [
    {
      column: "revenue",
      total_numeric: 80,
      iqr_outlier_count: 1,
      iqr_outlier_ratio: 0.0125,
      zscore_outlier_count: 1,
      lower_fence: 5,
      upper_fence: 20,
      mean: 18,
      std: 54,
      sample_values: [500],
      severity: "medium",
    },
  ],
  correlations: [
    {
      column_a: "revenue",
      column_b: "sessions",
      pearson_r: 0.85,
      sample_size: 80,
      strength: "strong",
    },
  ],
  selected_tests: [
    {
      test_id: "srm_check",
      name: "Sample Ratio Mismatch (Chi-Square)",
      priority: 100,
      status: "executed",
      rationale: "Detected two-group split column 'group'.",
      columns: ["group"],
    },
  ],
  ab_report: null,
  retention_report: null,
  execution_notes: ["Auto-executed A/B on 'group'."],
  summary: {
    text: "Autonomous summary fallback text.",
    used_fallback: true,
    fallback_reason: "Disabled",
    usage: {
      provider: "disabled",
      model: "none",
      latency_ms: 1,
      input_tokens: 0,
      output_tokens: 0,
      estimated_cost_usd: 0,
    },
  },
};

describe("AutonomousAnalysisView", () => {
  it("renders KPIs, analysis plan, anomalies, summary, and Markdown export", () => {
    render(
      <AutonomousAnalysisView
        file={new File(["a,b\n1,2\n"], "growth.csv", { type: "text/csv" })}
        question="Did conversion improve?"
        onQuestionChange={vi.fn()}
        summarize={true}
        onSummarizeChange={vi.fn()}
        loading={false}
        error={null}
        report={SAMPLE_REPORT}
        onRun={vi.fn()}
      />,
    );

    expect(screen.getByText("Autonomous Analysis")).toBeInTheDocument();
    expect(screen.getByText("Results: growth.csv")).toBeInTheDocument();
    expect(screen.getByText("Sample Ratio Mismatch (Chi-Square)")).toBeInTheDocument();
    expect(screen.getByText("Autonomous summary fallback text.")).toBeInTheDocument();

    const md = autonomousToMarkdown(SAMPLE_REPORT);
    expect(md).toContain("# Autonomous Analysis: growth.csv");
    expect(md).toContain("## Numeric Anomalies");
    expect(md).toContain("## AI Insights");
  });
});
