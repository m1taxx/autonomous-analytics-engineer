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
});
