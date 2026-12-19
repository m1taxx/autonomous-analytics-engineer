import { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";
import type { PlotlyFigure } from "../types/api";

interface PlotlyChartProps {
  figure?: PlotlyFigure;
  dark: boolean;
  height?: number;
}

export function PlotlyChart({ figure, dark, height = 340 }: PlotlyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || !figure) return;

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
    void Plotly.react(el, traces, themedLayout, {
      responsive: true,
      displaylogo: false,
    });

    const observer = new ResizeObserver(() => {
      void Plotly.react(el, traces, themedLayout, {
        responsive: true,
        displaylogo: false,
      });
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      Plotly.purge(el);
    };
  }, [figure, dark, height]);

  if (!figure) {
    return null;
  }

  return (
    <div
      ref={containerRef}
      className="w-full rounded-xl border border-[var(--aae-border)] bg-[var(--aae-surface)] p-3"
      style={{ minHeight: height }}
    />
  );
}

