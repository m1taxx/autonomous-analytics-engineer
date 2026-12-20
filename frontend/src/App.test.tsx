import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { SummaryPanel } from "./components/SummaryPanel";
import {
  abToMarkdown,
  formatPct,
  formatPValue,
  profileToMarkdown,
} from "./utils/export";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("AAE Web Dashboard", () => {
  it("renders sidebar navigation, switches views including SQL Editor, and toggles theme", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/sql/databases")) {
        return {
          ok: true,
          json: async () => ({ databases: [] }),
        } as Response;
      }
      return {
        ok: true,
        json: async () => ({ status: "ok", version: "0.4.0b0" }),
      } as Response;
    });

    render(<App />);

    expect(await screen.findByText("API v0.4.0b0")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dataset Profile" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "A/B Experiment" }));
    expect(
      screen.getByRole("heading", { name: "A/B Experiment Evaluation" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retention" }));
    expect(
      screen.getByRole("heading", { name: "Retention Analysis" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Workspace" }));
    expect(
      await screen.findByRole("heading", { name: "Workspace & Reporting" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "SQL Editor" }));
    expect(
      await screen.findByRole("heading", { name: "Read-Only SQL Editor" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("No allowlisted databases configured"),
    ).toBeInTheDocument();

    const themeButton = screen.getByRole("button", { name: "Light theme" });
    const hadDark = document.documentElement.classList.contains("dark");
    fireEvent.click(themeButton);
    await waitFor(() => {
      expect(document.documentElement.classList.contains("dark")).toBe(!hadDark);
    });
  });

  it("renders SummaryPanel with deterministic fallback badge", () => {
    render(
      <SummaryPanel
        summary={{
          text: "Deterministic summary text.",
          used_fallback: true,
          fallback_reason: "LLM provider disabled",
          usage: {
            provider: "disabled",
            model: "none",
            latency_ms: 0,
            input_tokens: 0,
            output_tokens: 0,
            estimated_cost_usd: 0,
          },
        }}
      />,
    );

    expect(screen.getByText("AI Insights")).toBeInTheDocument();
    expect(screen.getByText("Deterministic fallback")).toBeInTheDocument();
    expect(screen.getByText("Deterministic summary text.")).toBeInTheDocument();
  });

  it("formats values and builds Markdown exports from API responses", () => {
    expect(formatPct(0.6)).toBe("60.00%");
    expect(formatPct(null)).toBe("—");
    expect(formatPValue(0.00001)).toBe("1.00e-5");

    const profileMd = profileToMarkdown({
      info: { rows: 10, columns: 2, source_name: "sample.csv" },
      duplicate_rows: 0,
      issues: [],
      columns: [
        {
          name: "score",
          dtype: "float64",
          missing_count: 1,
          missing_ratio: 0.1,
          unique_count: 9,
          numeric_stats: null,
        },
      ],
    });
    expect(profileMd).toContain("sample.csv");
    expect(profileMd).toContain("10.00%");

    const abMd = abToMarkdown({
      source_name: "sample.csv",
      group_column: "version",
      control_group: "control",
      treatment_group: "treatment",
      alpha: 0.05,
      correction_method: "holm",
      flags: [],
      srm: {
        status: "ok",
        is_borderline: false,
        is_mismatch: false,
        chi_square: 0,
        p_value: 1,
        expected_ratio: [0.5, 0.5],
        groups: [
          { group: "control", count: 5, share: 0.5 },
          { group: "treatment", count: 5, share: 0.5 },
        ],
      },
      proportion_tests: [
        {
          metric: "retention_1",
          control_group: "control",
          treatment_group: "treatment",
          control_size: 5,
          treatment_size: 5,
          control_rate: 0.6,
          treatment_rate: 0.8,
          absolute_diff: 0.2,
          relative_diff: 0.3333,
          z_stat: 0.69,
          p_value: 0.49,
          adjusted_p_value: 0.49,
          significant: false,
          flags: [],
        },
      ],
      continuous_tests: [],
    });
    expect(abMd).toContain("retention_1");
    expect(abMd).toContain("60.00%");
    expect(abMd).toContain("80.00%");
  });
});
