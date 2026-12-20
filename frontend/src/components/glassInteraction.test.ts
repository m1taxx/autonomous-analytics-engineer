import type { PointerEvent } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { releaseGlassLight, trackGlassLight } from "./glassInteraction";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("liquid glass pointer optics", () => {
  function fixture(reduced: boolean) {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: reduced })));
    const surface = document.createElement("div");
    surface.className = "aae-glass";
    const child = document.createElement("span");
    surface.append(child);
    vi.spyOn(surface, "getBoundingClientRect").mockReturnValue({
      left: 10, top: 20, width: 200, height: 100, right: 210, bottom: 120,
      x: 10, y: 20, toJSON: () => ({}),
    });
    const event = { target: child, pointerType: "mouse", clientX: 110, clientY: 45 };
    return { surface, child, event: event as unknown as PointerEvent<HTMLElement> };
  }

  it("tracks a glass surface without changing React state and clears on exit", () => {
    const { surface, event } = fixture(false);
    trackGlassLight(event);
    expect(surface.style.getPropertyValue("--glass-x")).toBe("50.0%");
    expect(surface.style.getPropertyValue("--glass-y")).toBe("25.0%");
    expect(surface.dataset.glassTracking).toBe("true");
    releaseGlassLight(event);
    expect(surface.dataset.glassTracking).toBeUndefined();
    expect(surface.style.getPropertyValue("--glass-x")).toBe("");
  });

  it("does not track pointer effects with reduced motion", () => {
    const { surface, event } = fixture(true);
    trackGlassLight(event);
    expect(surface.dataset.glassTracking).toBeUndefined();
  });
});
