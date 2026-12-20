import { afterEach, describe, expect, it, vi } from "vitest";
import { animateChartMarks } from "./chartMotion";

afterEach(() => vi.unstubAllGlobals());

function createHost() {
  const host = document.createElement("div");
  host.innerHTML = '<svg><g class="barlayer"><g class="point"><path /></g></g><g class="scatterlayer"><path class="js-line"/><g class="points"/></g></svg>';
  const bar = host.querySelector<SVGPathElement>(".barlayer path")!;
  const line = host.querySelector<SVGPathElement>(".js-line")!;
  const points = host.querySelector<SVGElement>(".points")!;
  const animate = vi.fn().mockReturnValue({ cancel: vi.fn() });
  for (const mark of [bar, line, points]) Object.defineProperty(mark, "animate", { value: animate });
  Object.defineProperty(line, "getTotalLength", { value: () => 80 });
  return { host, animate };
}

describe("chart entrance motion", () => {
  it("animates rendered bars and lines without touching data or geometry", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    const { host, animate } = createHost();
    expect(animateChartMarks(host)).toHaveLength(3);
    expect(animate).toHaveBeenCalledWith(
      [{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }],
      expect.objectContaining({ duration: 720 }),
    );
    expect(animate).toHaveBeenCalledWith(
      [{ strokeDasharray: "80 80", strokeDashoffset: "80" },
        { strokeDasharray: "80 80", strokeDashoffset: "0" }],
      expect.objectContaining({ duration: 850 }),
    );
  });
  it("skips all entrance motion with reduced-motion enabled", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { host, animate } = createHost();
    expect(animateChartMarks(host)).toEqual([]);
    expect(animate).not.toHaveBeenCalled();
  });
});
