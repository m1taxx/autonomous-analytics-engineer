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
});
