# Automated live analytics QA

This is a real-model, real HTTP/SSE smoke suite, not a simulated LLM benchmark.
It uses synthetic sales and shipment tables only, and compares group means
against independent Python calculations. It never uploads a user's files or
uses paid/cloud providers. Configure the local provider in AI Settings before
running, preferably via the existing server environment so Docker rebuilds
preserve the configuration.

From the repository root on Windows:

```powershell
git pull --ff-only
.\scripts\auto-qa.ps1
```

- `-Quick`: just one Fast scenario for rapid debugging.
- `-Publish`: explicitly opt into posting the sanitized result as a comment on
  PR #44 via the authenticated GitHub CLI. No raw prompts, responses, SQL,
  API keys, endpoints, user files or server logs are included.
- `-Watch -Publish`: keep this terminal open. Poll the PR branch, fast-forward
  a clean checkout, rebuild Docker and publish once per new observed commit.
  Ctrl+C stops monitoring. It will refuse dirty or diverged checkouts.
- `-NoBuild`: test the already running API once without rebuilding; the
  reported Git SHA is then the checkout, not proof of the container build.

On macOS/Linux (or when Docker is already running):

```bash
python3 scripts/auto_qa.py --commit "$(git rev-parse HEAD)"
```

The Python client uses only the standard library. The default suite sends
three requests: Fast sales group comparison, Deep logistics comparison with
verified chart, and follow-up SQL after excluding flagged shipments. It passes
the previous reply and same conversation ID to the follow-up. This tests
multi-turn behavior but does not prove all memory paths are correct.

Reports are overwritten in `.aae-qa/latest.json` and `.aae-qa/latest.md`.
Exit 0 means all requested cases pass; 1 means at least one case failed;
2 indicates setup or transport failure. The suite checks actual mean values
per group and chart source provenance, not only the server's Verified badge.
It only recognizes mean-like metric names and unambiguous, pinned SQL aliases,
so a differently named but mathematically correct result can fail the strict
QA gate. Raw model output is not included in the report.

This suite checks the API contract, not browser rendering. It does not change
provider settings or claim a real success rate until run on the user's local
model. The standard unit tests exercise the harness without Ollama.
