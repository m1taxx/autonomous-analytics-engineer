import { useEffect, useRef, useState } from "react";
import { loadPlotly } from "./loadPlotly";
import { animateChartMarks } from "./chartMotion";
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
    let animations: Animation[] = [];
    setStatus("loading");

    const textColor = dark ? "#ededf2" : "#31292d";
    const gridColor = dark ? "#303139" : "#ded5df";
    const surfaceBg = "rgba(0,0,0,0)";

    const baseLayout = figure.layout ?? {};
    const palette = dark ? ["#bba5ed", "#58cbb5", "#efb86d", "#80b6fa", "#ec92ae"] : ["#7653aa", "#087d72", "#af6315", "#316ab5", "#b23965"];
    const yaxis = baseLayout.yaxis as Record<string, unknown> | undefined;
    const compact = frame.clientWidth > 0 && frame.clientWidth < 480;
    const themedLayout: Record<string, unknown> = {
      ...baseLayout,
      autosize: true,
      width: undefined,
      height,
      paper_bgcolor: surfaceBg,
      plot_bgcolor: surfaceBg,
      colorway: palette,
      barcornerradius: 7,
      bargap: baseLayout.bargap ?? 0.28,
      legend: { ...(baseLayout.legend as Record<string, unknown> | undefined), orientation: "h", y: 1.04, x: 0, font: { size: 11 } },
      hoverlabel: { bgcolor: dark ? "#27282d" : "#fffdfc", bordercolor: gridColor, font: { color: textColor, size: 12 } },
      font: {
        color: textColor,
        family: "Manrope, ui-sans-serif, system-ui, sans-serif",
      },
      xaxis: {
        ...(baseLayout.xaxis as Record<string, unknown> | undefined),
        gridcolor: gridColor,
        zerolinecolor: gridColor,
        showgrid: false,
        automargin: true,
      },
      yaxis: {
        ...yaxis,
        nticks: yaxis?.nticks ?? (compact ? 5 : 7),
        automargin: true,
        gridcolor: gridColor,
        zerolinecolor: gridColor,
      },
      margin: { t: baseLayout.title ? 76 : figure.data.length > 1 ? 48 : 26, r: compact ? 12 : 22, b: 42, l: compact ? 38 : 52 },
    };

    const traces = figure.data.map((trace, index) => {
      const marker = trace.marker as Record<string, unknown> | undefined;
      const color = palette[index % palette.length];
      if (trace.type === "bar" || trace.type === "histogram") {
        return {
          ...trace,
          marker: { ...marker, color: (marker?.color as string | undefined) ?? color, line: { width: 0 } },
        };
      }
      if (trace.type === "box") {
        return {
          ...trace,
          marker: { ...marker, color },
          line: { ...(trace.line as Record<string, unknown> | undefined), color },
        };
      }
      if (trace.type === "funnel") {
        return {
          ...trace,
          marker: { ...marker, color: palette.slice(0, Math.max(1, figure.data.length)) },
        };
      }
      if (trace.type === "heatmap") {
        return {
          ...trace,
          colorscale:
            trace.colorscale ??
            (dark
              ? [
                  [0, "#27282d"],
                  [0.5, "#6b4fa2"],
                  [1, "#bba5ed"],
                ]
              : [
                  [0, "#f2eef7"],
                  [0.5, "#9b7fe8"],
                  [1, "#533880"],
                ]),
        };
      }
      if (trace.type === "scatter") {
        const line = trace.line as Record<string, unknown> | undefined;
        return {
          ...trace,
          line: { ...line, width: line?.width ?? 2.5, color: line?.color ?? color },
          marker: { ...marker, color: marker?.color ?? line?.color ?? color, size: marker?.size ?? 6 },
        };
      }
      return trace;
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
          scrollZoom: false,
        });
        if (!active) return;
        animations = animateChartMarks(el);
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
      animations.forEach((animation) => animation.cancel());
      el.remove();
      if (plotly && !rendering) plotly.purge(el);
    };
  }, [figure, dark, height]);

  if (!figure) {
    return null;
  }

  return (
    <div
      className="aae-plot-surface w-full rounded-xl bg-[var(--aae-surface)] p-3"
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

