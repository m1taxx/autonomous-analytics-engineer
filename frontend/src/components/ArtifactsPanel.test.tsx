import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ArtifactsPanel } from "./ArtifactsPanel";
import type { ArtifactRecord } from "../types/api";

const ARTIFACTS: ArtifactRecord[] = [
  {
    id: "sql_1",
    kind: "sql",
    title: "Delay by hub SQL",
    current_version: 2,
    versions: [
      {
        version: 1,
        created_at: 1000,
        change_note: "Initial SQL",
        sql: "SELECT * FROM dataset LIMIT 10",
      },
      {
        version: 2,
        created_at: 2000,
        change_note: "Grouped by region",
        sql: "SELECT hub_region, AVG(delay_hours) FROM dataset GROUP BY hub_region",
      },
    ],
  },
];

describe("ArtifactsPanel", () => {
  it("renders latest version, switches to prior version, and triggers Refine", () => {
    const onRequestEdit = vi.fn();
    render(
      <ArtifactsPanel artifacts={ARTIFACTS} dark={false} onRequestEdit={onRequestEdit} />,
    );

    expect(screen.getByText(/SELECT hub_region/i)).toBeInTheDocument();
    const versionSelect = screen.getByLabelText("Artifact version");
    fireEvent.change(versionSelect, { target: { value: "1" } });
    expect(screen.getByText(/SELECT \* FROM dataset LIMIT 10/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Refine" }));
    expect(onRequestEdit).toHaveBeenCalledWith(ARTIFACTS[0]);
  });

  it("toggles fullscreen mode and exits on Escape", () => {
    render(<ArtifactsPanel artifacts={ARTIFACTS} dark={false} />);

    fireEvent.click(screen.getByRole("button", { name: "Expand" }));
    expect(screen.getByRole("button", { name: "Exit" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("button", { name: "Expand" })).toBeInTheDocument();
  });
});
