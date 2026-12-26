import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ResearchTimeline } from "./ResearchTimeline";
import type { ResearchTimelineStep } from "../types/api";

const STEPS: ResearchTimelineStep[] = [
  {
    step_id: "step_1_1_profile",
    index: 1,
    action: "call_tool",
    tool: "profile",
    status: "ok",
    duration_ms: 42,
    summary: "Profiled 9 rows across 5 columns.",
    goal: "Inspect dataset schema",
    hypothesis: "Delays may concentrate in one region",
    verified: false,
  },
  {
    step_id: "step_2_2_sql",
    index: 2,
    action: "call_tool",
    tool: "text_to_sql",
    status: "ok",
    duration_ms: 1250,
    summary: "Executed SQLite query returning 3 rows.",
    sql: "SELECT hub_region, AVG(delay_hours) FROM dataset GROUP BY hub_region",
    plan_revision: "Added grouped SQL after profiling",
    verified: false,
  },
];

describe("ResearchTimeline", () => {
  it("renders total real duration and expands step metadata and SQL", () => {
    render(<ResearchTimeline steps={STEPS} />);

    const toggle = screen.getByRole("button", { name: /Research Timeline/i });
    expect(toggle).toBeInTheDocument();
    expect(screen.getByText("2 steps")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(screen.getByText("profile")).toBeInTheDocument();
    expect(screen.getByText("text_to_sql")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /text_to_sql/i }));
    expect(screen.getByText(/SELECT hub_region/i)).toBeInTheDocument();
    expect(screen.getByText(/Added grouped SQL after profiling/i)).toBeInTheDocument();
  });

  it("renders budget_exhausted step as warn instead of ok and shows localized metadata", () => {
    const steps: ResearchTimelineStep[] = [
      {
        step_id: "step_gen_1",
        index: 1,
        action: "generating",
        status: "ok",
        duration_ms: 900,
        summary: "Synthesis finished (budget_exhausted).",
        goal: "Сравнить удержание игроков",
        hypothesis: "Группа B показывает более высокое удержание",
        rationale: "Проверяем различия между версиями игры",
        verified: false,
      },
    ];
    render(<ResearchTimeline steps={steps} defaultOpen={true} />);

    expect(screen.getByText("warn")).toBeInTheDocument();
    expect(screen.queryByText("ok")).not.toBeInTheDocument();
    expect(screen.getByText(/Сравнить удержание игроков/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /generating/i }));
    expect(screen.getByText(/Группа B показывает более высокое удержание/i)).toBeInTheDocument();
    expect(screen.getByText(/Проверяем различия между версиями игры/i)).toBeInTheDocument();
  });

  it("renders reused, verified_claim, rejected_claim, and incomplete_research statuses with details", () => {
    const steps: ResearchTimelineStep[] = [
      {
        step_id: "step_reuse",
        index: 1,
        action: "call_tool",
        tool: "group_agg",
        status: "reused",
        reused: true,
        source_step_id: "step_1_group_agg",
        duration_ms: 3,
        summary: "Reused cached computation.",
        verified: false,
      },
      {
        step_id: "step_finish",
        index: 2,
        action: "finish",
        status: "incomplete_research",
        duration_ms: 5,
        summary: "Research marked incomplete.",
        completed_parts: ["Profiled dataset"],
        remaining_parts: ["Cohort retention"],
        limitations: ["Missing date column"],
        verified: false,
      },
      {
        step_id: "step_verified",
        index: 3,
        action: "verify_claims",
        status: "verified_claim",
        duration_ms: 0,
        summary: "2 structured claim(s) verified.",
        verified: true,
      },
      {
        step_id: "step_rejected",
        index: 4,
        action: "verify_claims",
        status: "rejected_claim",
        duration_ms: 0,
        summary: "1 structured claim(s) rejected.",
        verified: false,
      },
    ];
    render(<ResearchTimeline steps={steps} defaultOpen={true} />);

    expect(screen.getByText("reused result")).toBeInTheDocument();
    expect(screen.getByText("incomplete research")).toBeInTheDocument();
    expect(screen.getByText("verified claim")).toBeInTheDocument();
    expect(screen.getByText("rejected claim")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /group_agg/i }));
    expect(screen.getByText("step_1_group_agg")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /finish/i }));
    expect(screen.getByText("Profiled dataset")).toBeInTheDocument();
    expect(screen.getByText("Cohort retention")).toBeInTheDocument();
    expect(screen.getByText("Missing date column")).toBeInTheDocument();
  });
});


it("shows the declared comparison and evidence without claiming causality", () => {
  const step: ResearchTimelineStep = {
    step_id: "step_hypothesis",
    index: 1,
    action: "hypothesis_check",
    status: "ok",
    duration_ms: 0,
    summary: "Observed comparison does not meet the criterion.",
    result_preview: {
      status: "criterion_not_met",
      criterion: {
        metric: "mean(delay)", left_group: "North", right_group: "South",
        operator: "gt",
      },
      left_value: 4, right_value: 40, unit: "number",
      evidence_ids: ["ev_north", "ev_south"],
    },
  };
  render(<ResearchTimeline steps={[step]} defaultOpen />);
  fireEvent.click(screen.getByRole("button", { name: /Hypothesis check/i }));
  expect(screen.getByText("Criterion not met")).toBeInTheDocument();
  expect(screen.getByText("North")).toBeInTheDocument();
  expect(screen.getByText("South")).toBeInTheDocument();
  expect(screen.getByText(/not a significance or causality test/i)).toBeInTheDocument();
  expect(screen.getByText("Evidence references (2)")).toBeInTheDocument();
});
