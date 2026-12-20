import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RichAgentMessage, retentionComparison } from "./RichAgentMessage";
import type { AgentChatMessage, AgentEvidenceRef } from "../types/api";

const ref = (id: string, label: string, value: unknown, display = String(value)): AgentEvidenceRef =>
  ({ id, label, value, display, source: "retention" });
const evidence = [
  ref("ev_ret_win_0_rate", "D1 retention rate", .5, "50.00%"),
  ref("ev_ret_win_1_rate", "D7 retention rate", .45, "45.00%"),
  ref("ev_ret_cohort_0_name", "Cohort 1 name", "gate_30"),
  ref("ev_ret_cohort_0_size", "Cohort 1 size", 20),
  ref("ev_ret_cohort_0_win_0_rate", "Cohort 1 D1 rate", .5, "50.00%"),
  ref("ev_ret_cohort_0_win_1_rate", "Cohort 1 D7 rate", .5, "50.00%"),
  ref("ev_ret_cohort_1_name", "Cohort 2 name", "gate_40"),
  ref("ev_ret_cohort_1_size", "Cohort 2 size", 20),
  ref("ev_ret_cohort_1_win_0_rate", "Cohort 2 D1 rate", .5, "50.00%"),
  ref("ev_ret_cohort_1_win_1_rate", "Cohort 2 D7 rate", .4, "40.00%"),
];
const message: AgentChatMessage = {
  id: "a", role: "assistant", createdAt: "2026-01-01T00:00:00Z",
  content: "**Retention** observed rates.", evidence,
  tools: [{ tool: "retention", status: "ok", summary: "Calculated" }],
  meta: { source_name: "players.csv", rows: 40, columns: 5, used_fallback: true,
    fallback_reason: null, provider: "deterministic", model: "aae-agent-v1", validation_ok: true },
};

describe("Rich analytical response", () => {
  it("uses exact rates, preserves ties, and never promotes missing values", () => {
    const result = retentionComparison(evidence);
    expect(result.winners).toEqual([["gate_30", "gate_40"], ["gate_30"]]);
    const sparse = evidence.map((r) => r.id === "ev_ret_cohort_1_win_1_rate" ? { ...r, value: null } : r);
    expect(retentionComparison(sparse).winners[1]).toEqual([]);
    expect(retentionComparison(sparse).groups[1].rates[1]).toBeNull();
  });

  it("renders an accessible table, compact evidence and retry", () => {
    const retry = vi.fn();
    render(<RichAgentMessage message={message} dark active={false} onRetry={retry}/>);
    expect(screen.getByText("Calculations validated")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Retention by group" })).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("gate_30")).toBeInTheDocument();
    expect(within(table).getByText("40.00%")).toBeInTheDocument();
    expect(screen.getByText("D1 · Tie")).toBeInTheDocument();
    expect(screen.getByText("D7 · gate_30")).toBeInTheDocument();
    const summary = screen.getByText("Evidence (10)");
    expect(summary.closest("details")?.open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("does not draw a report from failed or interrupted calculations", () => {
    const failed = { ...message, meta: { ...message.meta!, validation_ok: false } };
    const { rerender } = render(<RichAgentMessage message={failed} dark active={false}/>);
    expect(screen.getByText("Validation failed")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    rerender(<RichAgentMessage message={{ ...message, interrupted: true }} dark active={false}/>);
    expect(screen.queryByText("Calculations validated")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows the request error and exposes retry after interruption", () => {
    const retry = vi.fn();
    render(<RichAgentMessage message={{ ...message, interrupted: true,
      errorMessage: "Agent analysis failed. Retry or check server logs." }}
      dark active={false} onRetry={retry}/>);
    expect(screen.getByRole("alert")).toHaveTextContent("Agent analysis failed");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.queryByRole("button", { name: "Export Markdown" })).not.toBeInTheDocument();
  });

  it("does not request another test when retention windows were matched", () => {
    const combined = [...evidence, {
      ...ref("ev_ret_ab_matched", "Matched retention windows", "D1, D7"), source: "ab",
    }];
    render(<RichAgentMessage message={{ ...message, evidence: combined }} dark active={false}/>);
    expect(screen.getByText(/A\/B tests below cover D1, D7/)).toBeInTheDocument();
    expect(screen.queryByText(/requires a separate test/)).not.toBeInTheDocument();
  });

  it("labels model prose separately from numerical validation", () => {
    render(<RichAgentMessage message={{ ...message, evidence: [], content: "Result.\n**AI Interpretation:**\nUnverified meaning. [[ev_id,ev_x]]" }} dark active={false}/>);
    expect(screen.getByText("Meaning not independently verified")).toBeInTheDocument();
    expect(screen.queryByText(/ev_id,ev_x/)).not.toBeInTheDocument();
  });
});

it("keeps follow-ups short, with expandable full detail", () => {
  render(<RichAgentMessage message={{ ...message, content: "D1 is inconclusive.",
    meta: { ...message.meta!, response_mode: "compact",
      full_reply: "Full verified calculations.", cached_tools: ["retention"] } }}
    dark active={false}/>);
  expect(screen.getByText("D1 is inconclusive.")).toBeInTheDocument();
  expect(screen.getByText("Reused calculations: retention")).toBeInTheDocument();
  const detail = screen.getByText("Full analytical response").closest("details");
  expect(detail?.open).toBe(false);
  expect(within(detail!).getByText("Full verified calculations.")).toBeInTheDocument();
});
