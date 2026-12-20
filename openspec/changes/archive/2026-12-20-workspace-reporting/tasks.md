## 1. Specification
- [x] 1.1 Add `workspace-reporting` OpenSpec proposal, design, spec, and tasks and validate with `--strict`.

## 2. Workspace Store & Exports
- [x] 2.1 Add `frontend/src/utils/workspace.ts` (bounded `localStorage` history, metric extractors, report comparison).
- [x] 2.2 Add safe printable PDF export helper in `frontend/src/utils/export.ts`, button in `ExportButtons.tsx`, and `@media print` CSS in `index.css`.

## 3. UI & Performance
- [x] 3.1 Add `frontend/src/views/WorkspaceView.tsx` (history list, filters, reopen/delete/clear, side-by-side compare).
- [x] 3.2 Wire auto-saving, reopen handling, and `React.lazy` code-splitting into `frontend/src/App.tsx`.

## 4. Tests, Verification, Archive & Docs
- [x] 4.1 Add Vitest tests for `workspace.ts`, `WorkspaceView.tsx`, and PDF export escaping.
- [x] 4.2 Verify `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build`.
- [x] 4.3 Archive `workspace-reporting` OpenSpec change and update `README.md`.
