# Persistent Research Memory

## Why
Research context should survive a local API restart and browser reload without treating historical findings as current evidence.

## What Changes
- Optional bounded SQLite storage of validated reusable aggregate results and assessed hypothesis hints.
- Stable browser conversation identity tied to exact file contents, sheet and ordered extra files.
- Retain completed artifact snapshots and timeline in existing bounded local chat storage.
- Delete a conversation's server cache when deleting its chat.

## Scope
Single-user local AAE. Raw uploads are not retained by this feature; reattach them to continue. SQL replay hints remain process-local. No cloud memory service or automatic cross-dataset context transfer.
