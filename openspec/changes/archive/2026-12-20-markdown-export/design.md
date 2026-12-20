## Approach
Keep the existing API responses as the only source of analytics values. Use a shared Markdown text escaping helper, preserve null statistics as em dashes, and generate table rows from existing report data. Summary text is quoted and fallback provenance is explicit. SQL formatting uses the same utility.

The clipboard operation uses the browser Clipboard API, with a polite live region and temporary feedback. A failed or unavailable clipboard operation leaves file downloads available. No additional dependencies, network requests or analytical computation are needed.

## Trade-offs
Markdown uses inline line breaks in tables for readability; display depends on renderer support. JSON remains the complete machine-readable API response.
