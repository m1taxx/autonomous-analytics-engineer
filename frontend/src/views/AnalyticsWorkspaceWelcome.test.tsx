import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AnalyticsWorkspaceView } from "./AnalyticsWorkspaceView";

// JSDOM does not implement File.arrayBuffer/SubtleCrypto. The real content
// hashing contract is exercised independently in conversation.test.ts.
vi.mock("../utils/conversation", async (importOriginal) => ({
  ...await importOriginal<typeof import("../utils/conversation")>(),
  datasetScopeKey: vi.fn().mockResolvedValue("test-dataset-scope"),
}));

const { stream, update } = vi.hoisted(() => ({
  stream: vi.fn().mockResolvedValue(undefined),
  update: vi.fn().mockResolvedValue({ active_provider: "openai", active_model: "test-model" }),
}));
vi.mock("../api/client", () => ({
  streamAgent: stream,
  fetchLLMProviders: vi.fn().mockResolvedValue({
    active_provider: "ollama", active_model: "qwen2.5:7b",
    providers: [{ id: "ollama", model: "qwen2.5:7b" }, { id: "openai", model: "test-model" }],
  }),
  updateLLMSettings: update,
}));

describe("Analytics Workspace welcome canvas", () => {
  beforeEach(() => {
    window.localStorage.clear();
    stream.mockClear();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ default_engine: "duckdb", status: "ready" }) }));
  });

  it("welcomes new users, accepts dropped CSV and offers real analytical actions", async () => {
    render(<AnalyticsWorkspaceView initialFile={null} sheet="" dark useLlm onUseLlmChange={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "What would you like to explore?" })).toBeVisible();
    const drop = screen.getByText("Upload dataset").parentElement!;
    fireEvent.drop(drop, { dataTransfer: { files: [new File(["a,b\n1,2"], "demo.csv", { type: "text/csv" })] } });
    expect(await screen.findByText("Explore insights in demo.csv.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Discover patterns" }));
    await waitFor(() => expect(stream).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("heading", { name: "What would you like to explore?" })).not.toBeInTheDocument();
  });

  it("keeps deterministic mode and configured providers in one model control", async () => {
    const toggle = vi.fn();
    render(<AnalyticsWorkspaceView initialFile={null} sheet="" dark useLlm onUseLlmChange={toggle} />);
    await screen.findByRole("option", { name: "Ollama · qwen2.5:7b" });
    fireEvent.change(screen.getByRole("combobox", { name: "Active AI provider" }), { target: { value: "__deterministic" } });
    expect(toggle).toHaveBeenCalledWith(false);
    fireEvent.change(screen.getByRole("combobox", { name: "Active AI provider" }), { target: { value: "openai" } });
    await waitFor(() => expect(update).toHaveBeenCalledWith({ active_provider: "openai", active_model: "test-model" }));
    expect(toggle).toHaveBeenCalledWith(true);
  });
});
