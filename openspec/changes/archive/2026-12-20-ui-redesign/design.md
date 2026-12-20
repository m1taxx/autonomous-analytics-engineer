# Design

- Approved visual direction: MagicPath Graphite Liquid Glass, desktop and portrait.
- Dark warm graphite, serif display type, quiet lavender control accent and neutral treatment; light mode remains supported.
- Glass is limited to navigation, dataset upload, configuration and export controls; results stay opaque. CSS fallback and reduced-motion support preserve usability.
- The local generated optical-glass photo is compressed WebP, no CDN or runtime image fetch.
- A/B page leads with SRM status, rate comparison, group allocation and full results tables. Rates and effect values bind to existing API response; visual widths are mapped to a common 0–100% scale. Unlike the concept's sample-specific 0–50% axis, the scale works for arbitrary rates. Differences are labeled in percentage points.
- Configuration collapses on first report; before evaluation it is open. Interactive Plotly diagnostics remain available beneath results. No values are inferred from the mockup.
- Existing navigation, exports, AI Insights, read-only SQL and schema validation behavior remain unchanged.

## Optical refinement

The approved glass material now uses an offline procedural WebP displacement map and an SVG refraction filter. Supporting browsers apply SVG displacement to the actual backdrop; other browsers retain the blurred translucent material and a separately refracted local image layer. Pointer-following specular highlights are CSS variables, not React state. Short view, menu, settings and chart entry animations support reduced motion; numerical values, labels, and opaque analytical surfaces are unchanged. No animation loops or runtime dependencies.

Chromium visual QA uses synthetic mocked API responses at desktop and 390px mobile viewport, checks pointer tracking, SVG filter, no page-level overflow, and reduced motion. The maintainer approved the final desktop appearance in Zen. Mobile responsiveness was verified in Chromium, not on native mobile hardware.

## Frosted material refinement

Re-encoded the original photo at 1672×941 (WebP quality 92) to avoid enlarging a downsampled image. Glass controls and outer analytical panels no longer use painted borders. Neutral diffuse bevels and a softly blurred optical layer replace hard purple outlines; hover changes light and elevation only. Table row separators, warning semantics and accessible keyboard focus remain.

## Navigation refinement

Hover and selected items use the same corner radius; hover illumination is intentionally less intense than the selected state.
