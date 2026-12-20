import { expect, test, type Page } from "@playwright/test";

const SAMPLE_CSV = Buffer.from(
  "user_id,version,retention_1,retention_7,score\n" +
    "1,control,1,1,10\n" +
    "2,control,1,0,20\n" +
    "3,treatment,1,1,15\n" +
    "4,treatment,0,0,25\n",
  "utf-8",
);

const PROFILE_FIXTURE = {
  info: { rows: 4, columns: 5, source_name: "sample.csv" },
  duplicate_rows: 0,
  issues: [
    {
      code: "missing_values",
      severity: "info",
      column: "score",
      message: "Column 'score' has 0 missing value(s).",
    },
  ],
  columns: [
    {
      name: "user_id",
      dtype: "int64",
      missing_count: 0,
      missing_ratio: 0,
      unique_count: 4,
      numeric_stats: null,
    },
    {
      name: "score",
      dtype: "float64",
      missing_count: 0,
      missing_ratio: 0,
      unique_count: 4,
      numeric_stats: {
        mean: 17.5,
        std: 6.45,
        min: 10,
        q25: 13.75,
        median: 17.5,
        q75: 21.25,
        max: 25,
      },
    },
  ],
  summary: {
    text: "Deterministic fallback summary for sample.csv.",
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
  },
  charts: {
    missingness: {
      data: [{ type: "bar", x: ["user_id", "score"], y: [0, 0] }],
      layout: { title: { text: "Missingness" } },
    },
  },
};

const AB_FIXTURE = {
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
      { group: "control", count: 2, share: 0.5 },
      { group: "treatment", count: 2, share: 0.5 },
    ],
  },
  proportion_tests: [
    {
      metric: "retention_1",
      control_group: "control",
      treatment_group: "treatment",
      control_size: 2,
      treatment_size: 2,
      control_rate: 1.0,
      treatment_rate: 0.5,
      absolute_diff: -0.5,
      relative_diff: -0.5,
      z_stat: -1.15,
      p_value: 0.25,
      adjusted_p_value: 0.25,
      significant: false,
      flags: [],
    },
  ],
  continuous_tests: [],
  charts: {
    srm: {
      data: [{ type: "bar", x: ["control", "treatment"], y: [2, 2] }],
      layout: { title: { text: "SRM" } },
    },
    proportion: {
      data: [{ type: "bar", x: ["control", "treatment"], y: [1.0, 0.5] }],
      layout: { title: { text: "Proportion" } },
    },
  },
};

async function mockBaseApi(
  page: Page,
  options?: { sqlDatabases?: Array<{ alias: string }> },
) {
  await page.route("**/health", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "ok", version: "1.0.0" }),
    }),
  );

  await page.route("**/api/v1/sql/databases", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ databases: options?.sqlDatabases ?? [] }),
    }),
  );
}

test.describe("AAE Web Dashboard E2E", () => {
  test("navigates all views, persists theme toggle, and opens mobile drawer", async ({
    page,
  }) => {
    await mockBaseApi(page);
    await page.goto("/");

    await expect(page.getByText("API v1.0.0")).toBeVisible();
    const loaded = await page.evaluate(async () => {
      const faces = await Promise.all([400, 550, 700].map(
        (weight) => document.fonts.load(`${weight} 38px Manrope`),
      ));
      await document.fonts.ready;
      return faces.every((group) => group.length > 0 && group.every((face) => face.status === "loaded"));
    });
    expect(loaded).toBe(true);
    await expect(page.locator(".aae-page-title")).toHaveCSS("font-family", /Manrope/);
    const wordmarks = page.locator(".aae-wordmark");
    await expect(wordmarks).toHaveCount(2);
    for (const wordmark of await wordmarks.all()) {
      await expect(wordmark).toHaveCSS("font-family", /Georgia/);
    }
    await expect(page.locator("#root")).toHaveCSS("font-family", /Manrope/);
    await expect(
      page.getByRole("heading", { name: "Dataset Profile" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Schema Validation" }).click();
    await expect(
      page.getByRole("heading", { name: "Schema Validation" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "A/B Experiment" }).click();
    await expect(
      page.getByRole("heading", { name: "A/B Experiment Evaluation" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Retention" }).click();
    await expect(
      page.getByRole("heading", { name: "Retention Analysis" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "SQL Editor" }).click();
    await expect(
      page.getByRole("heading", { name: "Read-Only SQL Editor" }),
    ).toBeVisible();
    await expect(
      page.getByText("No allowlisted databases configured"),
    ).toBeVisible();

    // Default theme is dark; toggle to light and verify persistence across reload.
    await expect(page.locator("html")).toHaveClass(/dark/);
    await page.getByRole("button", { name: "Light theme" }).click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);
    await page.reload();
    await expect(page.locator("html")).not.toHaveClass(/dark/);

    // Mobile drawer navigation.
    await page.setViewportSize({ width: 390, height: 844 });
    const openMenu = page.getByRole("button", { name: /open menu/i });
    if (await openMenu.isVisible()) {
      await openMenu.click();
      await page.getByRole("button", { name: "Retention" }).click();
      await expect(
        page.getByRole("heading", { name: "Retention Analysis" }),
      ).toBeVisible();
    }
  });

  test("uploads CSV in Dataset Profile and renders AI Insights fallback", async ({
    page,
  }) => {
    await mockBaseApi(page);
    await page.route("**/api/v1/profile", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(PROFILE_FIXTURE),
      }),
    );

    await page.goto("/");
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: "sample.csv",
      mimeType: "text/csv",
      buffer: SAMPLE_CSV,
    });

    await page.getByLabel("AI Insights").check();
    await page.getByRole("button", { name: /Run Profile/i }).click();

    await expect(
      page.getByText("Deterministic fallback", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("Deterministic fallback summary for sample.csv."),
    ).toBeVisible();
    await expect(page.getByText("Rows", { exact: true })).toBeVisible();
  });

  test("uploads CSV in A/B Experiment and shows SRM and proportion metrics", async ({
    page,
  }) => {
    await mockBaseApi(page);
    await page.route("**/api/v1/ab", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(AB_FIXTURE),
      }),
    );

    await page.goto("/");
    await page.getByRole("button", { name: "A/B Experiment" }).click();
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: "sample.csv",
      mimeType: "text/csv",
      buffer: SAMPLE_CSV,
    });

    await page.getByRole("button", { name: /Evaluate A\/B/i }).click();
    await expect(page.getByText("SRM: ok")).toBeVisible();
    await expect(page.getByRole("cell", { name: "retention_1" })).toBeVisible();
    await expect(page.getByRole("cell", { name: "100.00%" })).toBeVisible();
    await expect(page.getByRole("cell", { name: "50.00%" })).toBeVisible();
  });

  test("executes allowlisted read-only SQL and displays HTTP 400 errors", async ({
    page,
  }) => {
    await mockBaseApi(page, { sqlDatabases: [{ alias: "demo" }] });
    await page.route("**/api/v1/sql", async (route) => {
      const body = route.request().postDataJSON() as { query?: string };
      if ((body.query ?? "").toUpperCase().includes("DROP")) {
        await route.fulfill({
          status: 400,
          contentType: "application/json",
          body: JSON.stringify({
            detail: "Only read-only SELECT queries are allowed.",
          }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          columns: ["cnt"],
          rows: [[4]],
          row_count: 1,
          truncated: false,
          max_rows: 100,
          elapsed_ms: 1.2,
        }),
      });
    });

    await page.goto("/");
    await page.getByRole("button", { name: "SQL Editor" }).click();
    await expect(page.getByRole("option", { name: "demo" })).toBeAttached();

    const editor = page.locator('textarea[aria-label="SQL query editor"]');
    await editor.fill("SELECT COUNT(*) AS cnt FROM players");
    await page.getByRole("button", { name: "Run Query" }).click();
    await expect(page.getByRole("columnheader", { name: "cnt" })).toBeVisible();
    await expect(page.getByRole("cell", { name: "4" })).toBeVisible();

    await editor.fill("DROP TABLE players");
    await page.getByRole("button", { name: "Run Query" }).click();
    await expect(
      page.getByText("Only read-only SELECT queries are allowed."),
    ).toBeVisible();
  });
  test("animates Plotly marks and respects reduced-motion", async ({ page }) => {
    await mockBaseApi(page);
    await page.route("**/api/v1/ab", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(AB_FIXTURE) }),
    );
    await page.addInitScript(() => {
      const original = Element.prototype.animate;
      Element.prototype.animate = function (frames, options) {
        if (this.matches(".barlayer .point > path")) {
          document.documentElement.dataset.aaeBarAnimated = "true";
        }
        return original.call(this, frames, options);
      };
    });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.goto("/");
    await page.getByRole("button", { name: "A/B Experiment" }).click();
    await page.locator('input[type="file"]').setInputFiles({
      name: "sample.csv", mimeType: "text/csv", buffer: SAMPLE_CSV,
    });
    await page.getByRole("button", { name: /Evaluate A\/B/i }).click();
    const diagnostics = page.getByText("Interactive charts and SRM diagnostics");
    await diagnostics.click();
    await expect(page.locator(".barlayer .point path").first()).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-aae-bar-animated", "true");
    await diagnostics.click();
    await expect(page.locator(".barlayer .point path")).toHaveCount(0);

    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.evaluate(() => delete document.documentElement.dataset.aaeBarAnimated);
    await diagnostics.click();
    await expect(page.locator(".barlayer .point path").first()).toBeVisible();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await expect(page.locator("html")).not.toHaveAttribute("data-aae-bar-animated", "true");
    await expect(page.getByRole("cell", { name: "100.00%" })).toBeVisible();
  });

  test("captures visual previews on desktop and mobile", async ({ page }, testInfo) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width: 1600, height: 1000 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await mockBaseApi(page);
    await page.route("**/api/v1/ab", (route) => route.fulfill({ json: AB_FIXTURE }));
    await page.route("**/api/v1/profile", (route) => route.fulfill({ json: PROFILE_FIXTURE }));
    const retention = {
      source_name: "sample.csv",
      total_users: 4,
      overall_windows: [
        { label: "D1", cohort_size: 4, retained_count: 3, rate: 0.75 },
        { label: "D7", cohort_size: 4, retained_count: 2, rate: 0.5 },
      ],
      cohorts: [
        { cohort_key: "control", cohort_size: 2, is_empty: false, windows: [
          { label: "D1", cohort_size: 2, retained_count: 2, rate: 1 },
          { label: "D7", cohort_size: 2, retained_count: 1, rate: 0.5 },
        ] },
        { cohort_key: "treatment", cohort_size: 2, is_empty: false, windows: [
          { label: "D1", cohort_size: 2, retained_count: 1, rate: 0.5 },
          { label: "D7", cohort_size: 2, retained_count: 1, rate: 0.5 },
        ] },
      ],
      charts: { retention: {
        data: [
          { type: "scatter", name: "Overall", x: ["D1", "D7"], y: [0.75, 0.5], mode: "lines+markers", connectgaps: false },
          { type: "scatter", name: "control", x: ["D1", "D7"], y: [1, 0.5], mode: "lines+markers", connectgaps: false },
          { type: "scatter", name: "treatment", x: ["D1", "D7"], y: [0.5, 0.5], mode: "lines+markers", connectgaps: false },
        ],
        layout: { title: { text: "Retention Curves" }, yaxis: { title: { text: "Retention Rate" }, range: [0, 1] } },
      } },
    };
    await page.route("**/api/v1/retention", (route) => route.fulfill({ json: retention }));

    const capture = async (name: string) => {
      await page.waitForLoadState("networkidle");
      await page.evaluate(async () => { await document.fonts.ready; });
      await page.mouse.move(0, 0);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: testInfo.outputPath(`visual-${name}.png`),
        fullPage: true,
        animations: "disabled",
        caret: "hide",
      });
    };
    await page.goto("/");
    await expect(page.locator("html")).toHaveClass(/dark/);
    await page.getByRole("button", { name: "Schema Validation" }).click();
    await expect(page.getByRole("heading", { name: "Schema Validation" })).toBeVisible();
    await capture("01-schema-dark");

    await page.locator('input[type="file"]').setInputFiles({
      name: "sample.csv", mimeType: "text/csv", buffer: SAMPLE_CSV,
    });
    await page.getByRole("button", { name: "Dataset Profile" }).click();
    await page.getByRole("button", { name: /Run Profile/i }).click();
    await expect(page.getByText("Rows", { exact: true })).toBeVisible();
    await expect(page.locator(".aae-plot-surface .main-svg").first()).toBeAttached();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await capture("02-profile-dark");

    await page.getByRole("button", { name: "A/B Experiment" }).click();
    await page.getByRole("button", { name: /Evaluate A\/B/i }).click();
    await expect(page.getByText("SRM: ok")).toBeVisible();
    await capture("03-ab-dark");
    await page.getByText("Interactive charts and SRM diagnostics").click();
    await expect(page.locator(".barlayer .point path").first()).toBeVisible();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await capture("04-ab-charts-dark");

    await page.getByRole("button", { name: "Retention", exact: true }).click();
    await page.getByRole("button", { name: "Compute Retention" }).click();
    await expect(page.locator(".scatterlayer .js-line").first()).toBeVisible();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await capture("05-retention-dark");
    await page.getByRole("button", { name: "Light theme" }).click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);
    await expect(page.locator(".scatterlayer .js-line").first()).toBeVisible();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await capture("06-retention-light");
    await page.getByRole("button", { name: "Dark theme" }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.locator("html")).toHaveClass(/dark/);
    await expect(page.locator(".scatterlayer .js-line").first()).toBeVisible();
    await expect(page.getByText("Loading chart…")).toHaveCount(0);
    await capture("07-retention-mobile");
  });


  test("Analytics Workspace sends both datasets and renders streamed evidence and chart", async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1600, height: 1000 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await mockBaseApi(page);
    await page.route("**/api/v1/warehouse/status", route => route.fulfill({
      json: { duckdb_available: true, parquet_available: true, default_engine: "duckdb", supported_formats: ["csv", "xlsx", "parquet"], install_hint: null },
    }));
    let receivedBoth = false;
    await page.route("**/api/v1/agent/stream", route => {
      const body = route.request().postData() ?? "";
      receivedBoth = body.includes('name="file"; filename="players.csv"') &&
        body.includes('name="extra_files"; filename="events.csv"');
      const events: Array<[string, unknown]> = [
        ["plan", { mode: "deterministic", iterations: 1, retries: 0, tool_calls_used: 2 }],
        ["tool", { tool: "sql_query", status: "ok", summary: "Joined 4 rows." }],
        ["validation", { name: "evidence_grounding", status: "ok", message: "Verified tool outputs." }],
        ["evidence", { items: [{ id: "ev_joined", label: "Joined rows", value: 4, display: "4", source: "sql_query" }] }],
        ["chart", { id: "retention-demo", title: "Retention by group (demo)", figure: { data: [{ type: "bar", x: ["control", "treatment"], y: [0.5, 1] }], layout: { yaxis: { range: [0, 1], title: { text: "D1 retention" } } } } }],
        ["token", { text: "Joined 4 rows. Control D1 retention is **50%**; treatment D1 retention is 100%. Demonstration fixture." }],
        ["done", { source_name: "players.csv", rows: 4, columns: 3, validation_ok: true, used_fallback: true, fallback_reason: "Demonstration fixture", provider: "deterministic", model: "aae-agent-v1" }],
      ];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("") });
    });
    await page.goto("/");
    await page.getByRole("button", { name: "Analytics Workspace", exact: true }).click();
    await expect(page.getByPlaceholder("Ask anything about your data...")).toBeVisible();
    await page.locator('input[type="file"][multiple]').setInputFiles([
      { name: "players.csv", mimeType: "text/csv", buffer: Buffer.from("user_id,variant,score\n1,control,10\n2,control,20\n3,treatment,30\n4,treatment,40\n") },
      { name: "events.csv", mimeType: "text/csv", buffer: Buffer.from("user_id,retention_1\n1,1\n2,0\n3,1\n4,1\n") },
    ]);
    await expect(page.getByText("players.csv", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("events.csv", { exact: true }).first()).toBeVisible();
    await page.getByPlaceholder("Ask anything about your data...").fill("Join players and events and compare D1 retention.");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByText(/Joined 4 rows\. Control D1 retention/)).toBeVisible();
    expect(receivedBoth).toBe(true);
    await expect(page.locator('[data-tool-state][title="Joined 4 rows."]')).toHaveAttribute("data-tool-state", "success");
    await expect(page.locator("[data-tool-state] .animate-spin")).toHaveCount(0);
    await expect(page.getByText("Calculations validated", { exact: true })).toBeVisible();
    await expect(page.locator("strong").filter({ hasText: /^50%$/ })).toBeVisible();
    await expect(page.getByText("Evidence (1)")).toBeVisible();
    await page.getByText("Evidence (1)").click();
    await expect(page.locator(".aae-rich-evidence dt").filter({ hasText: "Joined rows" })).toBeVisible();
    await expect(page.locator(".aae-plot-surface .barlayer .point path").first()).toBeVisible();
    await page.evaluate(async () => { await document.fonts.ready; });
    await page.mouse.move(0, 0);
    await page.screenshot({ path: testInfo.outputPath("visual-08-analytics-workspace-dark.png"), fullPage: true, animations: "disabled" });
    // A failed tool must not look active or be marked as validated.
    await page.route("**/api/v1/agent/stream", route => {
      const events: Array<[string, unknown]> = [
        ["tool", { tool: "profile", status: "error", summary: "Failed to profile." }],
        ["validation", { name: "evidence_grounding", status: "error", message: "No evidence." }],
        ["token", { text: "Unable to validate results." }],
        ["done", { source_name: "players.csv", rows: 4, columns: 3, validation_ok: false, used_fallback: true, provider: "deterministic", model: "aae-agent-v1" }],
      ];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("") });
    });
    await page.getByPlaceholder("Ask anything about your data...").fill("Profile the dataset.");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.locator('[data-tool-state][title="Failed to profile."]')).toHaveAttribute("data-tool-state", "error");
    await expect(page.getByText("Validation failed", { exact: true })).toBeVisible();
    await expect(page.getByText("Calculations validated", { exact: true })).toHaveCount(1);
    await expect(page.locator("[data-tool-state] .animate-spin")).toHaveCount(0);

    // Evidence-driven rich report: correct actual rates, a tie, and mobile layout.
    await page.route("**/api/v1/agent/stream", route => {
      const items = [
        { id: "ev_ret_win_0_rate", label: "D1 retention rate", value: .5, display: "50.00%" },
        { id: "ev_ret_win_1_rate", label: "D7 retention rate", value: .45, display: "45.00%" },
        ...["gate_30", "gate_40"].flatMap((name, i) => {
          const prefix = "ev_ret_cohort_" + i;
          return [
            { id: prefix + "_name", label: "Group name", value: name, display: name },
            { id: prefix + "_size", label: "Group size", value: 20, display: "20" },
            { id: prefix + "_win_0_rate", label: "D1 rate", value: .5, display: "50.00%" },
            { id: prefix + "_win_1_rate", label: "D7 rate", value: i ? .4 : .5, display: i ? "40.00%" : "50.00%" },
          ];
        }),
      ].map(item => ({ ...item, source: "retention" }));
      const events: Array<[string, unknown]> = [
        ["tool", { tool: "retention", status: "ok", summary: "Calculated retention." }],
        ["evidence", { items }],
        ["token", { text: "Descriptive comparison." }],
        ["done", { source_name: "players.csv", rows: 40, columns: 5, validation_ok: true, used_fallback: true, provider: "deterministic", model: "aae-agent-v1" }],
      ];
      return route.fulfill({ contentType: "text/event-stream", body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("") });
    });
    await page.getByPlaceholder("Ask anything about your data...").fill("Compare retention by group");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByRole("heading", { name: "Retention by group" })).toBeVisible();
    await expect(page.getByText("D1 · Tie")).toBeVisible();
    await expect(page.getByText("D7 · gate_30")).toBeVisible();
    await expect(page.getByRole("table").getByText("40.00%")).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath("visual-09-rich-response-dark.png"), fullPage: true, animations: "disabled" });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole("heading", { name: "Retention by group" })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath("visual-10-rich-response-mobile.png"), fullPage: true, animations: "disabled" });

  });

});
