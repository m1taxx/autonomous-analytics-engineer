import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiSettingsView } from "./AiSettingsView";

const OLLAMA_EP = ["http", "://", "127.0.0.1:11434"].join("");
const OPENAI_EP = ["https", "://", "api.openai.com/v1"].join("");

const mockProviders = {
  active_provider: "ollama",
  active_model: "qwen2.5:7b",
  allow_external: false,
  providers: [
    {
      id: "ollama",
      display_name: "Ollama (Local)",
      is_external: false,
      default_url: OLLAMA_EP,
      endpoint: OLLAMA_EP,
      model: "qwen2.5:7b",
      api_key_configured: false,
      capabilities: {
        streaming: true,
        model_listing: true,
        tool_calling: false,
        json_mode: false,
        is_local: true,
        requires_api_key: false,
        supports_custom_endpoint: true,
      },
      description: "Local Ollama runtime",
      allowed_endpoints: [OLLAMA_EP],
    },
    {
      id: "openai",
      display_name: "OpenAI API",
      is_external: true,
      default_url: OPENAI_EP,
      endpoint: OPENAI_EP,
      model: "gpt-4o-mini",
      api_key_configured: false,
      capabilities: {
        streaming: true,
        model_listing: true,
        tool_calling: true,
        json_mode: true,
        is_local: false,
        requires_api_key: true,
        supports_custom_endpoint: false,
      },
      description: "OpenAI API",
      allowed_endpoints: [OPENAI_EP],
    },
  ],
};

const mockSettings = {
  active_provider: "ollama",
  active_model: "qwen2.5:7b",
  endpoints: {
    ollama: OLLAMA_EP,
    openai: OPENAI_EP,
  },
  models: {
    ollama: "qwen2.5:7b",
    openai: "gpt-4o-mini",
  },
  allow_external: false,
  fast_budget_s: 90,
  deep_budget_s: 120,
  timeout_s: 90,
  max_output_tokens: null,
  max_tokens_per_request: null,
  max_cost_usd_per_request: null,
  allowed_endpoints: [OLLAMA_EP, OPENAI_EP],
  api_key_configured: { ollama: false, openai: false },
  external_data_policy: {
    transmitted: ["dataset_schema_and_column_names"],
    excluded: ["raw_dataset_rows"],
  },
};

const mockUsage = {
  total_records: 0,
  llm_calls: 0,
  input_tokens: null,
  output_tokens: null,
  total_tokens: null,
  estimated_cost_usd: null,
  cost_known: false,
  recent: [],
};

describe("AiSettingsView", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/v1/llm/providers")) {
          return new Response(JSON.stringify(mockProviders), { status: 200 });
        }
        if (url.endsWith("/api/v1/llm/settings") && (!init || init.method !== "PUT")) {
          return new Response(JSON.stringify(mockSettings), { status: 200 });
        }
        if (url.endsWith("/api/v1/llm/usage")) {
          return new Response(JSON.stringify(mockUsage), { status: 200 });
        }
        if (url.endsWith("/api/v1/llm/test")) {
          return new Response(
            JSON.stringify({
              ok: true,
              provider: "openai",
              model: "gpt-4o-mini",
              status: "ready",
              latency_ms: 42,
              models: ["gpt-4o-mini"],
              error_code: null,
              message: "Connected to openai (1 model(s) listed).",
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/api/v1/llm/settings") && init?.method === "PUT") {
          return new Response(
            JSON.stringify({
              ...mockSettings,
              active_provider: "openai",
              active_model: "gpt-4o-mini",
              allow_external: true,
              api_key_configured: { ollama: false, openai: true },
            }),
            { status: 200 },
          );
        }
        return new Response("{}", { status: 404 });
      }),
    );
  });

  it("switches provider, tests connection, shows N/A cost, and never stores API key in browser storage", async () => {
    render(<AiSettingsView />);
    await waitFor(() => {
      expect(screen.getByText("AI Gateway Settings")).toBeInTheDocument();
    });

    expect(screen.getAllByText("N/A").length).toBeGreaterThanOrEqual(2);

    fireEvent.change(screen.getByLabelText("Provider"), {
      target: { value: "openai" },
    });
    fireEvent.change(screen.getByLabelText("API Key"), {
      target: { value: "sk-browser-must-never-store" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Test Connection" }));
    await waitFor(() => {
      expect(screen.getByText(/ready \(42 ms\)/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() => {
      expect(
        screen.getByText(/saved on server \(API keys stay in memory only\)/i),
      ).toBeInTheDocument();
    });

    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect((screen.getByLabelText("API Key") as HTMLInputElement).value).toBe("");
  });
});
