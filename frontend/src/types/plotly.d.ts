declare module "plotly.js-dist-min" {
  export interface PlotlyFigureData {
    data: Array<Record<string, unknown>>;
    layout?: Record<string, unknown>;
  }

  const Plotly: {
    react(
      root: HTMLElement,
      data: Array<Record<string, unknown>>,
      layout?: Record<string, unknown>,
      config?: Record<string, unknown>,
    ): Promise<HTMLElement>;
    purge(root: HTMLElement): void;
    Plots: { resize(root: HTMLElement): Promise<HTMLElement> };
  };

  export default Plotly;
}

