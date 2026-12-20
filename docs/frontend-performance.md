# Frontend startup performance

## Measured production bundle

Vite production builds of v0.3.0-beta and the frontend performance change, using the same lockfile and local Node 24. Sizes are decimal kB from build output, not measured transfer times.

| JavaScript | Before | After |
|---|---:|---:|
| Static startup graph (raw) | 4,896.30 kB | 204.66 kB |
| Static startup graph (gzip) | 1,480.72 kB | 60.88 kB |
| Deferred Plotly chunk (raw) | — | 4,682.52 kB |

The static startup graph decreased by about 95.8%. The overall JavaScript payload is not significantly smaller for a user who opens a Plotly graph; it is deferred, not removed. First chart display still incurs the cost of loading/parsing Plotly. The Vite large-chunk warning is expected for that deferred chunk.

Profile and retention request Plotly only when a figure is present; A/B interactive diagnostics request it only when expanded. Closing the disclosure releases its plots; the ES module remains cached. Resize notifications resize existing plots rather than re-rendering them. All existing charts, theme styling, server results, and exports are preserved.

## Regression budget

After a production build, run:

```sh
cd frontend
npm run build
node scripts/check-bundle.mjs
```

CI traverses static imports in the Vite manifest and enforces a 300 KiB raw startup JS budget, with Plotly outside the static import graph.

## Verification

- TypeScript and 13 Vitest tests passed locally.
- Chromium against a production preview with mocked A/B API figures: no Plotly requests at startup or with collapsed diagnostics, one when first opened, cached on reopen/theme change, 390 px viewport without page-level horizontal overflow, and usable report and export controls when the chart chunk was blocked.
- Native Zen and actual server performance timings have not been measured. No backend or API contract changes.
