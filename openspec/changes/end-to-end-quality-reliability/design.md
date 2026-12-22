## Approach

The QA runner uploads synthetic fixtures to the existing real SSE API. A separate Python oracle computes expected group means. Verify final artifacts, matching group/metric values, scoped evidence IDs, chart point pairs and report revisions. A report is evidence-bound but its free commentary remains unverified. Preserve basic and quick suites; extended is opt-in.

Compare saved completed reports only when suite, budgets, case modes and oracles match. A scripted local provider verifies HTTP contracts in CI without pretending to measure real-model performance. Local model selection remains explicit and cloud calls are not part of live synthetic QA.
