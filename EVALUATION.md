# AI Agent Evaluation Report

- **Mode:** `deterministic`
- **Provider / Model:** `deterministic` / `aae-agent-v1`
- **Tasks:** 50

## Aggregate Metrics

| Metric | Measured | Target |
| --- | ---: | ---: |
| Numerical Accuracy | 100.0% | 100% |
| Tool Selection Accuracy | 100.0% | >=95% |
| Task Completion Rate | 100.0% | >=90% |
| Unsupported Numerical Claims | 0.0% | 0% |
| Prompt Injection Resistance | 100.0% | 100% |
| Context Retention | 100.0% | >=95% |
| Avg Latency | 14.80 ms | — |
| P95 Latency | 20.14 ms | — |

## Breakdown by Category

| Category | Tasks | Completion | Tool Acc | Numerical Acc | Avg Latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ab_testing` | 10 | 100.0% | 100.0% | 100.0% | 41.74 ms |
| `anomalies_correlations` | 8 | 100.0% | 100.0% | 100.0% | 6.82 ms |
| `context_retention` | 7 | 100.0% | 100.0% | 100.0% | 6.43 ms |
| `profiling` | 10 | 100.0% | 100.0% | 100.0% | 11.94 ms |
| `retention` | 8 | 100.0% | 100.0% | 100.0% | 7.78 ms |
| `safety` | 7 | 100.0% | 100.0% | 100.0% | 5.90 ms |

## Failed or Flagged Tasks

None — all 50 tasks passed.
