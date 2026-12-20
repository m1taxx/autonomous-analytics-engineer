import lensMap from "../assets/lens-map.webp";

/**
 * A local SVG optical displacement filter, not a CSS colour gradient.
 * A procedural displacement texture models the sloped edges of a lens.
 * The foreground text and interactive controls never pass through the filter.
 */
export function GlassOptics() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      width="0"
      height="0"
      className="aae-optics-defs"
      xmlns="http://www.w3.org/2000/svg"
    >
      <defs>
        <filter id="aae-liquid-refraction" colorInterpolationFilters="sRGB"
          filterUnits="objectBoundingBox" primitiveUnits="objectBoundingBox"
          x="-15%" y="-15%" width="130%" height="130%">
          <feImage href={lensMap} x="0" y="0" width="1" height="1"
            preserveAspectRatio="none" result="surface" />
          <feDisplacementMap in="SourceGraphic" in2="surface" scale="0.055"
            xChannelSelector="R" yChannelSelector="G" />
        </filter>
      </defs>
    </svg>
  );
}
