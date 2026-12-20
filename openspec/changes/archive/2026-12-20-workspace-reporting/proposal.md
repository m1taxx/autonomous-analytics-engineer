# Change: Workspace & Reporting

## Why
Users can run Dataset Profile, Schema Validation, A/B Experiment, Retention, and Autonomous Analysis, but results disappear on reload or tab switch, cannot be compared side by side, and lack printable PDF export. For `v0.6.0-beta`, AAE needs a local-first Workspace & Reporting layer that works cleanly offline and in hardened read-only containers.

## What Changes
- **Local-first analysis history (`frontend/src/utils/workspace.ts`)**:
  - Bounded `localStorage`-backed history (max 50 entries) with safe error handling.
  - Auto-saves completed reports across `profile`, `validate`, `ab`, `retention`, and `autonomous` tabs.
  - Extracts compact headline metrics for listing and side-by-side comparison.
- **PDF export (`frontend/src/utils/export.ts`, `frontend/src/components/ExportButtons.tsx`, `frontend/src/index.css`)**:
  - Add `Export PDF` button triggering a clean printable report document (print stylesheet, zero external CDNs, zero extra JS bundle weight).
- **Workspace & Comparison UI (`frontend/src/views/WorkspaceView.tsx`, `frontend/src/App.tsx`)**:
  - New **Workspace** navigation tab listing saved analyses with kind filter, **Open** (rehydrates report into its tab), **Delete**, **Clear All**, and side-by-side **Compare** mode (any 2 saved reports with metric delta computation).
- **Responsiveness & Performance**:
  - Print CSS (`@media print`) and clean responsive layouts for history and comparison tables on narrow viewports.
  - Lazy-load `WorkspaceView` and `SqlEditorView` with `React.lazy` + `Suspense` to keep the initial JS bundle lean.

## Non-Goals
- No server-side database writes (keeps Docker `read_only: true` security posture intact).
- No changes to deterministic backend analytics calculations.
