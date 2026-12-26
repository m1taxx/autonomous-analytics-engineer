import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ResearchTimeline } from "./ResearchTimeline";

it("shows measured join counts separately from sampled candidates", () => {
  const pair = {
    left_table: "orders", left_column: "user_id",
    right_table: "customers", right_column: "user_id",
  };
  render(<ResearchTimeline defaultOpen steps={[{
    step_id: "join_context", index: 1, action: "join_context",
    duration_ms: 2, status: "warn", summary: "Candidate keys",
    result_preview: [
      { ...pair, scan: "full_nonempty_text_keys", cardinality: "many_to_one",
        inner_join_rows: 15, left_unmatched_rows: 3, right_unmatched_rows: 1 },
      { ...pair, right_table: "tickets", scan: "sample_only" },
    ],
  }]} />);
  fireEvent.click(screen.getByText("Join diagnostics"));
  expect(screen.getByText(/many to one · Inner join rows 15/)).toBeTruthy();
  expect(screen.getByText(/Unmatched rows · Left 3 · Right 1/)).toBeTruthy();
  expect(screen.getByText(/Sample only · Cardinality unknown/)).toBeTruthy();
});
