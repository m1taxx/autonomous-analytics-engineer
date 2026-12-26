import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiAnalystView } from "./AiAnalystView";
import { AnalyticsWorkspaceView } from "./AnalyticsWorkspaceView";

// JSDOM does not implement File.arrayBuffer/SubtleCrypto. The real content
// hashing contract is exercised independently in conversation.test.ts.
vi.mock("../utils/conversation", async (importOriginal) => ({
  ...await importOriginal<typeof import("../utils/conversation")>(),
  datasetScopeKey: vi.fn().mockResolvedValue("test-dataset-scope"),
}));

const mockStreamAgent = vi.fn();

vi.mock("../api/client", () => ({
  streamAgent: (...args: unknown[]) => mockStreamAgent(...args),
  fetchLLMProviders: vi.fn().mockResolvedValue({
    active_provider: "ollama",
    active_model: "qwen2.5:7b",
    allow_external: false,
    providers: [],
  }),
  updateLLMSettings: vi.fn(),
}));

vi.mock("../components/PlotlyChart", () => ({
  PlotlyChart: () => <div data-testid="mock-plotly-chart" />,
}));

describe("Streaming reliability (replace, preliminary, fallback reason)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockStreamAgent.mockReset();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          duckdb_available: false,
          parquet_available: false,
          default_engine: "sqlite",
          supported_formats: ["csv"],
          install_hint: null,
        }),
      }),
    );
  });

  it("AiAnalystView handles onReplace and renders unverified_claim fallback reason", async () => {
    mockStreamAgent.mockImplementation(
      async (
        _params: unknown,
        handlers: {
          onToken?: (text: string) => void;
          onReplace?: (payload: {
            text: string;
            verified?: boolean;
            preliminary?: boolean;
            fallback_reason?: string | null;
            partial_preserved?: boolean;
          }) => void;
          onDone?: (meta: Record<string, unknown>) => void;
        },
      ) => {
        handlers.onToken?.("Dataset has 4 rows. Fake claim 999.9%.");
        handlers.onReplace?.({
          text: "Dataset has 4 rows.",
          verified: false,
          preliminary: false,
          fallback_reason: "unverified_claim",
          partial_preserved: true,
        });
        handlers.onDone?.({
          source_name: "cookie_cats.csv",
          rows: 4,
          columns: 4,
          validation_ok: true,
          verified: false,
          partial_preserved: true,
          used_fallback: true,
          fallback_reason: "unverified_claim",
          provider: "ollama",
          model: "qwen2.5:7b",
        });
      },
    );

    const file = new File(["a,b\n1,2\n"], "cookie_cats.csv", { type: "text/csv" });
    render(
      <AiAnalystView
        file={file}
        sheet=""
        dark={true}
        useLlm={true}
        onUseLlmChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText("Chat message"), {
      target: { value: "Compare retention" },
    });
    fireEvent.click(screen.getByLabelText("Send message"));

    expect(await screen.findByText("Dataset has 4 rows.")).toBeInTheDocument();
    expect(screen.queryByText(/999\.9%/)).not.toBeInTheDocument();
    expect(screen.getByTestId("fallback-reason-note")).toHaveTextContent(
      /Unverified claim removed/i,
    );
    expect(screen.getByTestId("fallback-reason-note")).toHaveTextContent(
      /verified partial statements kept/i,
    );
  });

  it("AnalyticsWorkspaceView shows preliminary badge while streaming and timeout reason after replace", async () => {
    let finishStream!: () => void;
    mockStreamAgent.mockImplementation(
      (
        _params: unknown,
        handlers: {
          onToken?: (text: string) => void;
          onReplace?: (payload: {
            text: string;
            verified?: boolean;
            preliminary?: boolean;
            fallback_reason?: string | null;
            partial_preserved?: boolean;
          }) => void;
          onDone?: (meta: Record<string, unknown>) => void;
        },
      ) =>
        new Promise<void>((resolve) => {
          handlers.onToken?.("Dataset has 4 rows. Partial draft");
          finishStream = () => {
            handlers.onReplace?.({
              text: "Dataset has 4 rows.\n\n*Generation timed out — verified statements above were kept.*",
              verified: false,
              preliminary: false,
              fallback_reason: "timeout",
              partial_preserved: true,
            });
            handlers.onDone?.({
              source_name: "cookie_cats.csv",
              rows: 4,
              columns: 4,
              validation_ok: true,
              verified: false,
              partial_preserved: true,
              used_fallback: true,
              fallback_reason: "timeout",
              provider: "ollama",
              model: "qwen2.5:7b",
            });
            resolve();
          };
        }),
    );

    const file = new File(["a,b\n1,2\n"], "cookie_cats.csv", { type: "text/csv" });
    render(
      <AnalyticsWorkspaceView
        initialFile={file}
        sheet=""
        dark={true}
        useLlm={true}
        onUseLlmChange={vi.fn()}
      />,
    );

    fireEvent.change(
      screen.getByPlaceholderText("Ask anything about your data..."),
      { target: { value: "Compare retention" } },
    );
    fireEvent.click(screen.getByLabelText("Send message"));

    expect(await screen.findByTestId("preliminary-badge")).toHaveTextContent(
      /Preliminary/i,
    );
    expect(screen.getByText(/Partial draft/)).toBeInTheDocument();

    finishStream();

    expect(await screen.findByTestId("fallback-reason-note")).toHaveTextContent(
      /Timeout/i,
    );
    expect(screen.getByText("Dataset has 4 rows.")).toBeInTheDocument();
    expect(screen.queryByTestId("preliminary-badge")).not.toBeInTheDocument();
  });
});
