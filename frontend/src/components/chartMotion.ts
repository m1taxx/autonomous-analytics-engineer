// Animate rendered marks, not data. Plotly retains the original values,
// scales, hover labels and null gaps throughout the entrance animation.
export function animateChartMarks(host: HTMLElement): Animation[] {
  if (typeof window.matchMedia !== "function" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches) return [];

  const animations: Animation[] = [];
  const play = (element: SVGElement, frames: Keyframe[], options: KeyframeAnimationOptions) => {
    if (typeof element.animate !== "function") return;
    try {
      animations.push(element.animate(frames, options));
    } catch {
      // Animation is optional; the completed chart remains visible.
    }
  };
  const bars = host.querySelectorAll<SVGPathElement>(".barlayer .point > path");
  bars.forEach((bar, index) => {
    // All AAE API bar charts are vertical, nonnegative rates.
    bar.style.transformBox = "fill-box";
    bar.style.transformOrigin = "center bottom";
    play(bar, [{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], {
      duration: 720, delay: Math.min(index * 24, 144),
      easing: "cubic-bezier(.18,.8,.2,1)", fill: "backwards",
    });
  });

  host.querySelectorAll<SVGPathElement>(".scatterlayer .js-line").forEach((line) => {
    try {
      const length = line.getTotalLength();
      if (!Number.isFinite(length) || length <= 0) return;
      play(line, [
        { strokeDasharray: `${length} ${length}`, strokeDashoffset: String(length) },
        { strokeDasharray: `${length} ${length}`, strokeDashoffset: "0" },
      ], { duration: 850, easing: "ease-out", fill: "backwards" });
    } catch {
      // Hidden/empty line segments need no entrance animation.
    }
  });
  host.querySelectorAll<SVGElement>(".scatterlayer .points").forEach((points) => {
    play(points, [{ opacity: 0 }, { opacity: 1 }], {
      duration: 250, delay: 570, easing: "ease-out", fill: "backwards",
    });
  });
  return animations;
}
