import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ChartExplorer, SnapshotTable } from "./ResultsExplorer";

vi.mock("./PlotlyChart", () => ({ PlotlyChart: () => <div>Plot</div> }));

it("shows exact coordinate pairs and restores the chart", () => {
  const figure = { data: [{ type: "bar", name: "Delay", x: [0, 14], y: ["East", "West"], orientation: "h" }] };
  render(<ChartExplorer figure={figure} height={320} dark />);
  fireEvent.click(screen.getByRole("button", { name: "Data" }));
  expect(screen.getByText("West").closest("tr")).toHaveTextContent("Delay14West");
  expect(screen.getByText("0")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Chart" }));
  expect(screen.getByText("Plot")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Reset view" }));
  expect(screen.getByText("Plot")).toBeInTheDocument();
});

it("does not invent coordinates for a heatmap", () => {
  render(<ChartExplorer figure={{data: [{type: "heatmap", z: [[1]]}]}} height={320} dark />);
  expect(screen.queryByRole("button", { name: "Data" })).toBeNull();
});

it("sorts numbers, leaves nulls last, resets sorting and preserves the source", () => {
  const table = { columns: ["Revenue"], rows: [[12], [null], [2]], row_count: 3 };
  render(<SnapshotTable table={table} title="Sales" />);
  const sort = screen.getByRole("button", { name: "Revenue" });
  const values = () => within(screen.getByRole("table")).getAllByRole("cell").map(c => c.textContent);
  fireEvent.click(sort);
  expect(values()).toEqual(["2", "12", "—"]);
  fireEvent.click(sort);
  expect(values()).toEqual(["12", "2", "—"]);
  fireEvent.click(sort);
  expect(values()).toEqual(["12", "—", "2"]);
  expect(table.rows).toEqual([[12], [null], [2]]);
});

it("filters across pages and labels bounded snapshots", () => {
  const table = { columns: ["ID"], rows: Array.from({length: 55}, (_, i) => [i]), row_count: 100 };
  render(<SnapshotTable table={table} title="Orders" />);
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByText("54")).toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "17" } });
  expect(screen.getByText("17")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("1 of 55 displayed snapshot rows · bounded preview");
});
