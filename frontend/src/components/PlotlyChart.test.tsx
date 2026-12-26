import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PlotlyChart } from "./PlotlyChart";
import { loadPlotly } from "./loadPlotly";

vi.mock("./loadPlotly", () => ({ loadPlotly: vi.fn() }));

type Plotly = Awaited<ReturnType<typeof loadPlotly>>;
const figure = {
  data: [{ type: "bar", x: ["a"], y: [0.25] }],
  layout: { title: "Example" },
};
const createLibrary = () => ({
  react: vi.fn<Plotly["react"]>().mockImplementation(async (root) => root),
  purge: vi.fn<Plotly["purge"]>(),
  Plots: { resize: vi.fn<Plotly["Plots"]["resize"]>().mockImplementation(async (root) => root) },
});

beforeEach(() => {
  vi.resetAllMocks();
});

afterEach(() => vi.unstubAllGlobals());

describe("deferred Plotly charts", () => {
  it("does not load Plotly without a figure", () => {
    const { container } = render(<PlotlyChart dark />);
    expect(container).toBeEmptyDOMElement();
    expect(loadPlotly).not.toHaveBeenCalled();
  });

  it("loads on demand, preserves data and purges the plot on unmount", async () => {
    const library = createLibrary();
    vi.mocked(loadPlotly).mockResolvedValue(library);
    const { unmount } = render(<PlotlyChart dark figure={figure} />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading chart");
    await waitFor(() => expect(library.react).toHaveBeenCalledOnce());
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    const [host, data, layout] = library.react.mock.calls[0];
    expect(data).toMatchObject(figure.data);
    expect(data[0]).toMatchObject({ marker: { color: "#bba5ed" } });
    expect(figure.data[0]).not.toHaveProperty("marker");
    expect(layout).toMatchObject({ title: "Example", paper_bgcolor: "rgba(0,0,0,0)" });
    unmount();
    expect(library.purge).toHaveBeenCalledWith(host);
  });

  it("resizes only on a positive changed width without rendering again", async () => {
    const library = createLibrary();
    let resize!: ResizeObserverCallback;
    const disconnect = vi.fn();
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: ResizeObserverCallback) { resize = callback; }
      observe() {}
      disconnect = disconnect;
    });
    vi.mocked(loadPlotly).mockResolvedValue(library);
    const { unmount } = render(<PlotlyChart dark figure={figure} />);
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    const host = library.react.mock.calls[0][0];
    const frame = host.parentElement!;
    let width = 320;
    Object.defineProperty(frame, "clientWidth", { get: () => width });
    const notify = () => resize([], {} as ResizeObserver);
    notify();
    notify();
    width = 0;
    notify();
    expect(library.Plots.resize).toHaveBeenCalledExactlyOnceWith(host);
    expect(library.react).toHaveBeenCalledOnce();
    unmount();
    expect(disconnect).toHaveBeenCalledOnce();
  });

  it("ignores a library load that resolves after unmount", async () => {
    const library = createLibrary();
    let resolve!: (value: Plotly) => void;
    vi.mocked(loadPlotly).mockReturnValue(new Promise((done) => { resolve = done; }));
    const { unmount } = render(<PlotlyChart dark figure={figure} />);
    unmount();
    await act(async () => { resolve(library); });
    expect(library.react).not.toHaveBeenCalled();
  });

  it("purges a pending render only after it settles on its own detached host", async () => {
    const library = createLibrary();
    let resolve!: (value: HTMLElement) => void;
    library.react.mockImplementation(() => new Promise((done) => { resolve = done; }));
    vi.mocked(loadPlotly).mockResolvedValue(library);
    const { unmount } = render(<PlotlyChart dark figure={figure} />);
    await waitFor(() => expect(library.react).toHaveBeenCalledOnce());
    const host = library.react.mock.calls[0][0];
    unmount();
    expect(host.isConnected).toBe(false);
    expect(library.purge).not.toHaveBeenCalled();
    await act(async () => { resolve(host); });
    expect(library.purge).toHaveBeenCalledExactlyOnceWith(host);
  });

  it("reports a failed chunk load without crashing", async () => {
    vi.mocked(loadPlotly).mockRejectedValue(new Error("chunk unavailable"));
    render(<PlotlyChart dark figure={figure} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Report data and exports remain available");
  });

  it("reports a failed renderer without an unhandled rejection", async () => {
    const library = createLibrary();
    library.react.mockRejectedValue(new Error("render unavailable"));
    vi.mocked(loadPlotly).mockResolvedValue(library);
    render(<PlotlyChart dark figure={figure} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Chart unavailable");
  });
});

it("preserves supplied numeric formats and scatter encodings", async () => {
  const library = createLibrary();
  vi.mocked(loadPlotly).mockResolvedValue(library);
  const trace = { type: "scatter", x: [1, 2], y: [20, 40], marker: { size: [5, 10], color: [20, 40] } };
  const yaxis = { title: "Rate per day", tickformat: ".2f" };
  render(<PlotlyChart dark figure={{ data: [trace], layout: { yaxis } }} />);
  await waitFor(() => expect(library.react).toHaveBeenCalledOnce());
  const [, data, layout] = library.react.mock.calls[0];
  expect(layout).toMatchObject({ yaxis });
  expect(data[0]).toMatchObject(trace);
});
