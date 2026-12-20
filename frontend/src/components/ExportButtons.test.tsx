import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ExportButtons } from "./ExportButtons";

const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
const markdown = "# Report\n\n| Test |\n";

function setClipboard(value: unknown) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value });
}

afterEach(() => {
  vi.useRealTimers();
  if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});

describe("ExportButtons", () => {
  it("copies exactly the downloadable Markdown and clears the success status", async () => {
    vi.useFakeTimers();
    const writeText = vi.fn().mockResolvedValue(undefined);
    setClipboard({ writeText });
    render(<ExportButtons baseName="test" data={{}} markdown={markdown} />);
    expect(screen.getByRole("button", { name: "Export JSON" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Export Markdown" })).toBeEnabled();

    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Copy Markdown" })));
    expect(writeText).toHaveBeenCalledOnce();
    expect(writeText).toHaveBeenCalledWith(markdown);
    expect(screen.getByText("Copied")).toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
    expect(screen.queryByText("Copied")).not.toBeInTheDocument();
  });

  it("reports denied clipboard access without claiming success", async () => {
    setClipboard({ writeText: vi.fn().mockRejectedValue(new Error("Denied")) });
    render(<ExportButtons baseName="test" data={{}} markdown={markdown} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy Markdown" }));
    expect(await screen.findByText("Copy failed. Use Export Markdown.")).toBeInTheDocument();
    expect(screen.queryByText("Copied")).not.toBeInTheDocument();
  });

  it("offers download fallback when the Clipboard API is unavailable", async () => {
    setClipboard(undefined);
    render(<ExportButtons baseName="test" data={{}} markdown={markdown} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy Markdown" }));
    expect(await screen.findByText("Copy failed. Use Export Markdown.")).toBeInTheDocument();
  });
});
