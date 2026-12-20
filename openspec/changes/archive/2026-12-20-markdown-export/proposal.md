## Why
Dashboard Markdown reports omit useful evidence already returned by the API and can produce malformed tables when names contain pipes or newlines.

## What Changes
- Include quality issues, continuous A/B results, retention cohorts and optional summary provenance.
- Escape untrusted table text and offer one-click copying with feedback.
- Document the v0.4.0-beta changes without changing versions or API contracts.

## Impact
Frontend report formatting, shared export controls, tests and documentation only.
