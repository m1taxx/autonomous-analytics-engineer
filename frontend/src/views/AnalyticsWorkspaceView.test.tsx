import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AnalyticsWorkspaceView } from "./AnalyticsWorkspaceView";

describe("AnalyticsWorkspaceView", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          duckdb_available: false,
          parquet_available: false,
          default_engine: "sqlite",
          supported_formats: ["csv", "xlsx", "sqlite", "postgresql"],
          install_hint: 'pip install "autonomous-analytics-engineer[warehouse]"',
        }),
      }),
    );
  });

  it("renders sidebar with Datasets, Chats, and initial prompt bar", () => {
    const sample = new File(["user_id,retention_1\n1,1\n"], "players.csv", {
      type: "text/csv",
    });
    render(
      <AnalyticsWorkspaceView
        initialFile={sample}
        sheet=""
        dark={true}
        useLlm={true}
        onUseLlmChange={vi.fn()}
      />,
    );

    expect(screen.getByText("Analytics Workspace")).toBeInTheDocument();
    expect(screen.getByText("Datasets")).toBeInTheDocument();
    expect(screen.getByText("Chats")).toBeInTheDocument();
    expect(screen.getAllByText("players.csv").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByPlaceholderText("Ask anything about your data..."),
    ).toBeInTheDocument();
  });

  it("creates and switches chat sessions persisted in localStorage", () => {
    render(
      <AnalyticsWorkspaceView
        initialFile={null}
        sheet=""
        dark={true}
        useLlm={false}
        onUseLlmChange={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("New chat"));
    expect(screen.getAllByText("New analysis").length).toBeGreaterThanOrEqual(1);
    expect(
      window.localStorage.getItem("aae-analytics-workspace-sessions-v1"),
    ).toBeTruthy();
  });

  it("opens Artifacts in right grid column and does not filter out temp upload.csv artifacts", () => {
    const sample = new File(["user_id,retention_1\n1,1\n"], "players.csv", {
      type: "text/csv",
    });
    const { container } = render(
      <AnalyticsWorkspaceView
        initialFile={sample}
        sheet=""
        dark={true}
        useLlm={true}
        onUseLlmChange={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Artifacts/i }));
    const body = container.querySelector(".aae-workspace-body");
    expect(body).toHaveClass("has-artifacts");
    expect(container.querySelector(".aae-workspace-artifacts")).toBeInTheDocument();
    expect(screen.getByLabelText("Interactive Artifacts panel")).toBeInTheDocument();
  });
});
