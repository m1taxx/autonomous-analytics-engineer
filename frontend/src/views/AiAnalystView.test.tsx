import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiAnalystView } from "./AiAnalystView";

const mockStreamAgent = vi.fn();

vi.mock("../api/client", () => ({
  streamAgent: (...args: unknown[]) => mockStreamAgent(...args),
}));

vi.mock("../components/PlotlyChart", () => ({
  PlotlyChart: () => <div data-testid="mock-plotly-chart" />,
}));

describe("AiAnalystView", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockStreamAgent.mockReset();
  });

  it("renders starter prompts and warns when sending without a dataset", async () => {
    render(
      <AiAnalystView
        file={null}
        sheet=""
        dark={true}
        useLlm={false}
        onUseLlmChange={vi.fn()}
      />,
    );

    expect(screen.getByRole("heading", { name: "AI Analyst" })).toBeInTheDocument();
    expect(screen.getByText("Compare A/B groups and check SRM")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Compare A/B groups and check SRM"));
    expect(
      await screen.findByText(/Upload a CSV or XLSX dataset above/i),
    ).toBeInTheDocument();
  });

  it("streams plan, tool, validation, evidence, chart, and tokens", async () => {
    mockStreamAgent.mockImplementation(
      async (
        _params: unknown,
        handlers: {
          onPlan?: (plan: {
            mode: string;
            iterations: number;
            retries: number;
            tool_calls_used: number;
          }) => void;
          onTool?: (tool: { tool: string; status: string; summary: string }) => void;
          onValidation?: (check: {
            name: string;
            status: "ok" | "warn" | "error";
            message: string;
          }) => void;
          onEvidence?: (
            items: Array<{
              id: string;
              label: string;
              value: unknown;
              display: string;
              source: string;
            }>,
          ) => void;
          onChart?: (chart: {
            id: string;
            title: string;
            figure: { data: Array<Record<string, unknown>> };
          }) => void;
          onToken?: (text: string) => void;
          onDone?: (meta: {
            source_name: string;
            rows: number;
            columns: number;
            validation_ok: boolean;
            used_fallback: boolean;
            fallback_reason: string | null;
            provider: string;
            model: string;
          }) => void;
        },
      ) => {
        handlers.onPlan?.({
          mode: "deterministic",
          iterations: 1,
          retries: 0,
          tool_calls_used: 1,
        });
        handlers.onTool?.({ tool: "ab", status: "ok", summary: "A/B report ready" });
        handlers.onValidation?.({
          name: "ab_srm_check",
          status: "ok",
          message: "SRM check passed.",
        });
        handlers.onEvidence?.([
          {
            id: "ev_rows",
            label: "Rows",
            value: 100,
            display: "100",
            source: "profile",
          },
        ]);
        handlers.onChart?.({
          id: "srm",
          title: "SRM group split",
          figure: { data: [] },
        });
        handlers.onToken?.("**SRM** check passed.");
        handlers.onDone?.({
          source_name: "players.csv",
          rows: 100,
          columns: 5,
          validation_ok: true,
          used_fallback: true,
          fallback_reason: "deterministic",
          provider: "deterministic",
          model: "aae-agent-v1",
        });
      },
    );

    const file = new File(["a,b\n1,2\n"], "players.csv", { type: "text/csv" });
    render(
      <AiAnalystView
        file={file}
        sheet=""
        dark={true}
        useLlm={false}
        onUseLlmChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Chat message"), {
      target: { value: "Check SRM" },
    });
    fireEvent.click(screen.getByLabelText("Send message"));

    expect(await screen.findByText("ab")).toBeInTheDocument();
    expect(await screen.findByText("Calculations validated")).toBeInTheDocument();
    const disclosure = screen.getByText("Evidence (1)");
    expect(disclosure.closest("details")?.open).toBe(false);
    fireEvent.click(disclosure);
    expect(screen.getByText("Rows")).toBeInTheDocument();
    expect(screen.getByTestId("mock-plotly-chart")).toBeInTheDocument();
    expect(screen.getByText(/deterministic · aae-agent-v1/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /clear chat/i }));
    expect(screen.getByText("Ask anything about your dataset")).toBeInTheDocument();
  });
});
