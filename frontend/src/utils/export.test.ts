import { describe, expect, it } from "vitest";
import type { ABResponse, ProfileResponse, RetentionResponse, SummaryResult } from "../types/api";
import {
  abToMarkdown, escapeMarkdownCell, formatNum, profileToMarkdown,
  retentionToMarkdown, sqlResultToMarkdown,
} from "./export";

const summary: SummaryResult = {
  text: "First line\nSecond | line",
  used_fallback: true,
  fallback_reason: "Provider disabled",
  usage: {
    provider: "disabled", model: "none", latency_ms: 0,
    input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0,
  },
};

describe("Markdown report exports", () => {
  it("escapes pipes, backslashes, HTML and all newline forms", () => {
    expect(escapeMarkdownCell("a|b\r\nc\rd\ne\u2028f\u2029g"))
      .toBe("a\\|b<br>c<br>d<br>e<br>f<br>g");
    expect(escapeMarkdownCell("x\\y <img> & [link]"))
      .toBe("x\\\\y &lt;img&gt; &amp; \\[link\\]");
  });

  it("exports profile issues and preserves fallback provenance", () => {
    const profile: ProfileResponse = {
      info: { rows: 2, columns: 1, source_name: "test.csv" },
      duplicate_rows: 0,
      columns: [{
        name: "foo|bar\nnext", dtype: "str", missing_count: 1,
        missing_ratio: 0.5, unique_count: 1, numeric_stats: null,
      }],
      issues: [
        { code: "missing_values", severity: "warning", column: "foo|bar", message: "Missing\nvalue" },
        { code: "duplicate_rows", severity: "info", column: null, message: "Duplicates" },
      ],
      summary,
    };
    const md = profileToMarkdown(profile);
    expect(md).toContain("| foo\\|bar<br>next | str | 1 | 50.00% | 1 |");
    expect(md).toContain("**warning — missing_values** (foo\\|bar): Missing<br>value");
    expect(md).toContain("(table): Duplicates");
    expect(md).toContain("## AI Insights");
    expect(md).toContain("Deterministic fallback");
    expect(md).toContain("Provider disabled");
    expect(md).toContain("> First line\n> Second \\| line");
    const noSummary = profileToMarkdown({ ...profile, issues: [], summary: undefined });
    expect(noSummary).toContain("No issues found.");
    expect(noSummary).not.toContain("AI Insights");
  });

  it("includes Mann–Whitney statistics and handles unavailable values", () => {
    const report: ABResponse = {
      source_name: "test.csv", group_column: "group",
      control_group: "A", treatment_group: "B", alpha: 0.05,
      correction_method: "holm", flags: [],
      srm: {
        status: "ok", is_borderline: false, is_mismatch: false, chi_square: 0,
        p_value: 1, expected_ratio: [0.5, 0.5], groups: [],
      },
      proportion_tests: [{
        metric: "D|1", control_group: "A", treatment_group: "B",
        control_size: 10, treatment_size: 10, control_rate: 0.1, treatment_rate: 0.2,
        absolute_diff: 0.1, relative_diff: 1, z_stat: 0.5, p_value: 0.6,
        adjusted_p_value: 0.6, significant: false, flags: [],
      }],
      continuous_tests: [{
        metric: "rounds|played", control_group: "A", treatment_group: "B",
        control_size: 20, treatment_size: 21, control_median: 10,
        treatment_median: 12.5, control_mean: 10, treatment_mean: 13,
        u_stat: 82, z_stat: null, p_value: 0.001, adjusted_p_value: 0.002,
        significant: true, outlier_count: 0, outlier_max: null, flags: [],
      }, {
        metric: "empty", control_group: "A", treatment_group: "B",
        control_size: 0, treatment_size: 0, control_median: null,
        treatment_median: null, control_mean: null, treatment_mean: null,
        u_stat: null, z_stat: null, p_value: null, adjusted_p_value: null,
        significant: false, outlier_count: 0, outlier_max: null, flags: [],
      }],
      summary: { ...summary, used_fallback: false, fallback_reason: null },
    };
    const md = abToMarkdown(report);
    expect(md).toContain("| D\\|1 | 10.00% | 20.00%");
    expect(md).toContain("Mann–Whitney U");
    expect(md).toContain("| rounds\\|played | 20 | 21 | 10 | 12.5 | 82 | 0.0010 | 0.0020 | yes |");
    expect(md).toContain("| empty | 0 | 0 | — | — | — | — | — | no |");
    expect(md).toContain("LLM-generated summary");
    expect(md).not.toContain("Provider disabled");
    expect(abToMarkdown({ ...report, continuous_tests: [], summary: undefined }))
      .toContain("No continuous tests.");
    expect(formatNum(10, 0)).toBe("10");
  });

  it("exports cohort windows, null rates and cohorts without windows", () => {
    const report: RetentionResponse = {
      source_name: "test.csv", total_users: 2,
      overall_windows: [{ label: "D|1", cohort_size: 2, retained_count: 1, rate: 0.5 }],
      cohorts: [
        { cohort_key: "A|B", cohort_size: 2, is_empty: false, windows: [
          { label: "D\n7", cohort_size: 2, retained_count: 1, rate: 0.5 },
        ] },
        { cohort_key: "empty", cohort_size: 0, is_empty: true, windows: [
          { label: "D7", cohort_size: 0, retained_count: 0, rate: null },
        ] },
        { cohort_key: "no windows", cohort_size: 0, is_empty: true, windows: [] },
      ],
      summary,
    };
    const md = retentionToMarkdown(report);
    expect(md).toContain("| D\\|1 | 2 | 1 | 50.00% |");
    expect(md).toContain("| A\\|B | 2 | no | D<br>7 | 2 | 1 | 50.00% |");
    expect(md).toContain("| empty | 0 | yes | D7 | 0 | 0 | — |");
    expect(md).toContain("| no windows | 0 | yes | — | — | — | — |");
    expect(md).toContain("## AI Insights");
    expect(retentionToMarkdown({ ...report, cohorts: [], summary: undefined }))
      .toContain("No cohorts.");
  });

  it("escapes SQL column names and result cells and identifies truncated results", () => {
    const md = sqlResultToMarkdown({
      dialect: "sqlite", columns: ["a|b", "status"], rows: [["x\ny", null]],
      row_count: 1, truncated: true, elapsed_ms: 5,
    });
    expect(md).toContain("| a\\|b | status |");
    expect(md).toContain("| x<br>y | — |");
    expect(md).toContain("Results truncated.");
  });
});
