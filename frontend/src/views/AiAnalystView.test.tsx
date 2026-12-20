import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiAnalystView } from "./AiAnalystView";

const mockStreamChat = vi.fn();

vi.mock("../api/client", () => ({
  streamChat: (...args: unknown[]) => mockStreamChat(...args),
}));

vi.mock("../components/PlotlyChart", () => ({
  PlotlyChart: () => <div data-testid="mock-plotly-chart" />,
}));

describe("AiAnalystView", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockStreamChat.mockReset();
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

  it("streams tool badges, inline charts, and tokens when dataset is attached", async () => {
    mockStreamChat.mockImplementation(
      async (
        _params: unknown,
        handlers: {
          onTool?: (tool: { tool: string; status: string; summary: string }) => void;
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
            used_fallback: boolean;
            fallback_reason: string | null;
            provider: string;
            model: string;
          }) => void;
        },
      ) => {
        handlers.onTool?.({ tool: "ab", status: "ok", summary: "A/B report ready" });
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
          used_fallback: true,
          fallback_reason: "deterministic",
          provider: "deterministic",
          model: "aae-tools",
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
    expect(screen.getByText("SRM")).toBeInTheDocument();
    expect(screen.getByTestId("mock-plotly-chart")).toBeInTheDocument();
    expect(screen.getByText(/deterministic · aae-tools/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /clear chat/i }));
    expect(screen.getByText("Ask anything about your dataset")).toBeInTheDocument();
  });
});
