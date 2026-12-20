import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ABResponse } from "../types/api";
import { ABTestView } from "./ABTestView";
import Plotly from "plotly.js-dist-min";

const report: ABResponse = {
  source_name: "sample.csv", group_column: "version",
  control_group: "baseline", treatment_group: "variant",
  alpha: 0.05, correction_method: "holm", flags: [],
  srm: {
    status: "borderline", is_borderline: true, is_mismatch: false,
    chi_square: 6.9, p_value: 0.0086, expected_ratio: [1, 1],
    groups: [{ group: "baseline", count: 44700, share: 0.4956 },
      { group: "variant", count: 45489, share: 0.5044 }],
  },
  proportion_tests: [{
    metric: "retained", control_group: "baseline", treatment_group: "variant",
    control_size: 44700, treatment_size: 45489,
    control_rate: 0.1902, treatment_rate: 0.182,
    absolute_diff: -0.0082, relative_diff: null, z_stat: null,
    p_value: 0.0016, adjusted_p_value: 0.0031, significant: true, flags: [],
  }, {
    metric: "missing", control_group: "baseline", treatment_group: "variant",
    control_size: 0, treatment_size: 0,
    control_rate: null, treatment_rate: null, absolute_diff: null, relative_diff: null,
    z_stat: null, p_value: null, adjusted_p_value: null, significant: false, flags: [],
  }],
  continuous_tests: [],
  charts: { srm: { data: [{ type: "bar", x: ["baseline"], y: [0.4956] }] } },
};

describe("Graphite A/B results", () => {
  it("keeps source values, nulls, diagnostics and configuration editable", async () => {
    const onRun = vi.fn();
    const onFormChange = vi.fn();
    render(<ABTestView file={new File(["a"], "sample.csv")} dark summarize={false}
      onSummarizeChange={vi.fn()} form={{ groupCol: "version", control: "baseline",
        treatment: "variant", propMetrics: "retained,missing", contMetrics: "", alpha: "0.05",
        correction: "holm" }} onFormChange={onFormChange} loading={false} error={null}
      report={report} onRun={onRun} />);
    expect(screen.getByRole("status")).toHaveTextContent("borderline");
    expect(screen.getByRole("status")).toHaveTextContent("0.0086");
    expect(screen.getByLabelText("retained control: 19.02%")).toBeInTheDocument();
    expect(screen.getByLabelText("missing control: —")).toBeInTheDocument();
    expect(screen.getByText("0.0031")).toBeInTheDocument();
    expect(screen.getByText("-0.82")).toBeInTheDocument();
    const diagnostics = screen.getByText("Interactive charts and SRM diagnostics").closest("details")!;
    expect(diagnostics).not.toHaveAttribute("open");
    expect(Plotly.react).not.toHaveBeenCalled();
    diagnostics.open = true;
    fireEvent(diagnostics, new Event("toggle"));
    await waitFor(() => expect(Plotly.react).toHaveBeenCalledOnce());
    diagnostics.open = false;
    fireEvent(diagnostics, new Event("toggle"));
    await waitFor(() => expect(Plotly.purge).toHaveBeenCalledOnce());
    const configuration = screen.getByText("Configuration").closest("details")!;
    expect(configuration).not.toHaveAttribute("open");
    fireEvent.click(screen.getByText("Configuration"));
    fireEvent.change(screen.getByLabelText("Group column"), { target: { value: "segment" } });
    expect(onFormChange).toHaveBeenCalledWith(expect.objectContaining({ groupCol: "segment" }));
    fireEvent.click(screen.getByRole("button", { name: "Evaluate A/B" }));
    expect(onRun).toHaveBeenCalledOnce();
  });
});
