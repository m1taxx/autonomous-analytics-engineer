import type { PointerEvent } from "react";

const GLASS_SELECTOR = ".aae-glass, .aae-nav-active, .aae-glass-action";

function getGlass(target: EventTarget | null): HTMLElement | null {
  return target instanceof Element ? target.closest<HTMLElement>(GLASS_SELECTOR) : null;
}

export function trackGlassLight(event: PointerEvent<HTMLElement>) {
  if (event.pointerType !== "mouse" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const surface = getGlass(event.target);
  if (!surface) return;
  const rect = surface.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const x = Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100));
  const y = Math.max(0, Math.min(100, (event.clientY - rect.top) / rect.height * 100));
  surface.style.setProperty("--glass-x", `${x.toFixed(1)}%`);
  surface.style.setProperty("--glass-y", `${y.toFixed(1)}%`);
  surface.dataset.glassTracking = "true";
}

export function releaseGlassLight(event: PointerEvent<HTMLElement>) {
  const surface = getGlass(event.target);
  if (!surface || (event.relatedTarget instanceof Node && surface.contains(event.relatedTarget))) return;
  delete surface.dataset.glassTracking;
  surface.style.removeProperty("--glass-x");
  surface.style.removeProperty("--glass-y");
}
