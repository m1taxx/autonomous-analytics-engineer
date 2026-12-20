import { useEffect, useRef, useState } from "react";
import { loadPlotly } from "./loadPlotly";
import type { PlotlyFigure } from "../types/api";

interface PlotlyChartProps {
  figure?: PlotlyFigure;
  dark: boolean;
  height?: number;
}

export function PlotlyChart({ figure, dark, height = 340 }: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    const frame = containerRef.current;
    if (!frame || !figure) return;

    // Each effect owns its own host, so a late Plotly promise cannot mutate
    // the next report or theme after cleanup.
    const el = document.createElement("div");
    el.className = "w-full";
    frame.appendChild(el);
    let active = true;
    let rendering = false;
    let plotly: Awaited<ReturnType<typeof loadPlotly>> | undefined;
    let observer: ResizeObserver | undefined;
    setStatus("loading");

    const textColor = dark ? "#eee9e7" : "#31292d";
    const gridColor = dark ? "#40383c" : "#ded5df";
    const surfaceBg = "rgba(0,0,0,0)";

    const baseLayout = figure.layout ?? {};
    const themedLayout: Record<string, unknown> = {
      ...baseLayout,
      autosize: true,
      height,
      paper_bgcolor: surfaceBg,
      plot_bgcolor: surfaceBg,
      colorway: dark ? ["#c3a7ed", "#8d8280", "#8fb4a3", "#d4a478"] : ["#7653aa", "#70656a", "#407d63", "#a06631"],
      font: {
        color: textColor,
        family: "Inter, ui-sans-serif, system-ui, sans-serif",
      },
      xaxis: {
        ...(baseLayout.xaxis as Record<string, unknown> | undefined),
        gridcolor: gridColor,
        zerolinecolor: gridColor,
      },
      yaxis: {
        ...(baseLayout.yaxis as Record<string, unknown> | undefined),
        gridcolor: gridColor,
        zerolinecolor: gridColor,
      },
      margin: { t: 48, r: 20, b: 48, l: 56 },
    };

    const palette = dark ? ["#c3a7ed", "#8d8280"] : ["#7653aa", "#70656a"];
    const traces = figure.data.map((trace, index) => {
      const marker = trace.marker as Record<string, unknown> | undefined;
      return marker && typeof marker.color === "string"
        ? { ...trace, marker: { ...marker, color: palette[index % palette.length] } }
        : trace;
    });
    void (async () => {
      try {
        const library = await loadPlotly();
        if (!active) return;
        plotly = library;
        rendering = true;
        await library.react(el, traces, themedLayout, {
          responsive: true,
          displaylogo: false,
        });
        if (!active) return;
        setStatus("ready");

        // Resize the existing plot rather than rebuilding it on every
        // ResizeObserver notification (including notifications from Plotly).
        let lastWidth = frame.clientWidth;
        observer = new ResizeObserver(() => {
          const width = frame.clientWidth;
          if (!active || width <= 0 || width === lastWidth) return;
          lastWidth = width;
          void library.Plots.resize(el).catch(() => {
            // A hidden or detached plot may reject a resize.
          });
        });
        observer.observe(frame);
      } catch {
        if (active) {
          // Don't leave a partially drawn figure behind a failure message.
          plotly?.purge(el);
          plotly = undefined;
          el.remove();
          setStatus("error");
        }
      } finally {
        rendering = false;
        if (!active && plotly) plotly.purge(el);
      }
    })();

    return () => {
      active = false;
      observer?.disconnect();
      el.remove();
      if (plotly && !rendering) plotly.purge(el);
    };
  }, [figure, dark, height]);

  if (!figure) {
    return null;
  }

  return (
    <div
      className="w-full rounded-xl bg-[var(--aae-surface)] p-3"
      style={{ minHeight: height }}
    >
      <div ref={containerRef} />
      {status === "loading" && (
        <p role="status" className="p-4 text-sm text-[var(--aae-text-muted)]">
          Loading chart…
        </p>
      )}
      {status === "error" && (
        <p role="alert" className="p-4 text-sm text-[var(--aae-text-muted)]">
          Chart unavailable. Report data and exports remain available.
        </p>
      )}
    </div>
  );
}

