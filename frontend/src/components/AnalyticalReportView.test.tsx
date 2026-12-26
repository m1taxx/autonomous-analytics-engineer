import { describe, expect, it } from "vitest";
import { reportHtml } from "./AnalyticalReportView";
import type { AnalyticalReport } from "../types/api";

describe("analytical report export", () => {
  it("escapes model strings and includes source references without active scripts", async () => {
    const report: AnalyticalReport = {
      title: "<script>alert(1)</script>",
      dataset: "orders.csv",
      execution_id: "exec1",
      sections: [{
        kind: "findings", heading: "Revenue",
        evidence: [{
          id: "ev1", label: "Total", display: "100",
          source: "group_agg", source_step_id: "step1",
        }],
        commentary: '<img src=x onerror="alert(1)">',
      }],
      checked_hypotheses: [],
    };
    const html = await reportHtml(report, true);
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img src=x");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("ev1");
    expect(html).toContain("step1");
    expect(html).toContain("Historical snapshot");
    expect(html).toContain("not independently verified");
  });
});
