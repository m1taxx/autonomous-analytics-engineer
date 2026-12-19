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

    const textColor = dark ? "#e2e8f0" : "#0f172a";
    const gridColor = dark ? "#1e293b" : "#e2e8f0";
    const surfaceBg = "rgba(0,0,0,0)";

    const baseLayout = figure.layout ?? {};
    const themedLayout: Record<string, unknown> = {
      ...baseLayout,
      autosize: true,
      height,
      paper_bgcolor: surfaceBg,
      plot_bgcolor: surfaceBg,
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

    void Plotly.react(el, figure.data, themedLayout, {
      responsive: true,
      displaylogo: false,
    });

    const observer = new ResizeObserver(() => {
      void Plotly.react(el, figure.data, themedLayout, {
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
