// Vite emits Plotly as a separate, locally served chunk.
export async function loadPlotly() {
  return (await import("plotly.js-dist-min")).default;
}
