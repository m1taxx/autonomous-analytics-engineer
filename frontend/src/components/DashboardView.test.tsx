import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DashboardView } from "./DashboardView";
import type { DashboardData } from "../types/api";

vi.mock("./PlotlyChart", () => ({ PlotlyChart: () => <div>Interactive chart</div> }));

const dashboard: DashboardData = {
  title: "Regional sales",
  dataset: "sales.csv",
  tiles: [
    {
      id: "kpi", kind: "metric", span: 1, title: "Revenue", display: "15.00",
      data_ref: "group_agg", source_step_id: "step_1", evidence_ids: ["ev_1"],
    },
    {
      id: "chart", kind: "chart", span: 2, title: "By region",
      data_ref: "group_agg", source_step_id: "step_1", evidence_ids: ["ev_1"],
      figure: { data: [], layout: {} },
    },
    {
      id: "table", kind: "table", span: 2, title: "Result table",
      data_ref: "group_agg", source_step_id: "step_1", evidence_ids: ["ev_1"],
      table_data: {
        columns: ["region", "revenue"],
        rows: [["North", 15], ["South", 30]],
        row_count: 2, truncated: false,
      },
    },
  ],
};

describe("DashboardView", () => {
  it("renders verified metrics and charts, and filters only displayed table rows", () => {
    render(<DashboardView dashboard={dashboard} dark={false} expanded verified />);
    expect(screen.getByText("15.00")).toBeInTheDocument();
    expect(screen.getByText("Interactive chart")).toBeInTheDocument();
    expect(screen.getByText("Data provenance verified")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "North" } });
    expect(screen.getByText("North")).toBeInTheDocument();
    expect(screen.queryByText("South")).not.toBeInTheDocument();
    expect(screen.getByText("1 of 2 displayed snapshot rows")).toBeInTheDocument();
    expect(screen.getByText("15.00")).toBeInTheDocument();
  });

  it("does not claim old client-side versions were revalidated", () => {
    render(<DashboardView dashboard={dashboard} dark expanded={false} verified={false} />);
    expect(screen.getByText("Historical version · not revalidated")).toBeInTheDocument();
    expect(screen.queryByText("Data provenance verified")).not.toBeInTheDocument();
  });
});
