import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildPrintableReportHtml } from "../utils/export";
import {
  compareSavedReports,
  type SavedAnalysisRecord,
} from "../utils/workspace";
import { WorkspaceView } from "./WorkspaceView";

const REC_A: SavedAnalysisRecord = {
  id: "rec-a",
  kind: "profile",
  title: "Profile · a.csv",
  sourceName: "a.csv",
  createdAt: "2026-12-20T09:00:00.000Z",
  metrics: { Rows: 100, "Quality Issues": 2 },
  payload: { info: { rows: 100 } },
  markdown: "# Dataset Profile: a.csv\n",
};

const REC_B: SavedAnalysisRecord = {
  id: "rec-b",
  kind: "profile",
  title: "Profile · b.csv",
  sourceName: "b.csv",
  createdAt: "2026-12-20T10:00:00.000Z",
  metrics: { Rows: 150, "Quality Issues": 1 },
  payload: { info: { rows: 150 } },
  markdown: "# Dataset Profile: b.csv\n",
};

describe("Workspace & Reporting", () => {
  it("computes numeric deltas in compareSavedReports", () => {
    const rows = compareSavedReports(REC_A, REC_B);
    expect(rows.find((r) => r.metric === "Rows")?.delta).toBe(50);
    expect(rows.find((r) => r.metric === "Quality Issues")?.delta).toBe(-1);
  });

  it("escapes untrusted HTML in printable PDF output", () => {
    const html = buildPrintableReportHtml("<script>alert(1)</script>", "a <b>bold</b> | test");
    expect(html).not.toContain("<script>alert(1)</script>");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).toContain("&lt;b&gt;bold&lt;/b&gt;");
  });

  it("renders saved history, comparison table, and triggers open/delete", () => {
    const onOpen = vi.fn();
    const onDelete = vi.fn();
    render(
      <WorkspaceView
        records={[REC_B, REC_A]}
        onOpen={onOpen}
        onDelete={onDelete}
        onClearAll={vi.fn()}
      />,
    );

    expect(screen.getByText("Compare Two Saved Reports")).toBeInTheDocument();
    expect(screen.getByText("+50")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "Open" })[0]);
    expect(onOpen).toHaveBeenCalledWith(REC_B);

    fireEvent.click(screen.getByRole("button", { name: "Delete b.csv" }));
    expect(onDelete).toHaveBeenCalledWith("rec-b");
  });
});
