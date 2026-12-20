# Design: Workspace & Reporting

## Local-First Storage
- Key: `aae-workspace-history-v1` in `window.localStorage`.
- Max entries: `50` (newest first).
- Stored record (`SavedAnalysisRecord`): `id`, `kind`, `title`, `sourceName`, `createdAt`, `metrics` (`Record<string, number | string | null>`), `payload` (`unknown`), `markdown` (`string`).
- Graceful degradation when `localStorage` throws (quota exceeded or privacy mode) or contains corrupted JSON.

## PDF Export
- Uses a dependency-free printable HTML document rendered via a hidden `iframe` or print helper (`window.print()`) with escaped HTML entities (`escapeHtml`) so untrusted dataset names or SQL text cannot inject HTML/JS.
- Keeps the Vite production bundle lean with zero third-party PDF libraries.

## Comparison Engine
- `compareSavedReports(a, b)` aligns union of metric keys across two saved records and computes numeric `delta = b - a` when both values are finite numbers.

## Performance
- Lazy-load `WorkspaceView` and `SqlEditorView` via `React.lazy` so initial dashboard startup stays well within the JS bundle budget.
