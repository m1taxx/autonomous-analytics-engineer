## 1. Specification
- [x] 1.1 Add `ai-evaluation` OpenSpec change and validate with `--strict`.

## 2. Agent Hardening & Evaluation Suite
- [x] 2.1 Harden wall-clock `timeout_s` check in `src/aae/agent/graph.py` tool executor.
- [x] 2.2 Add `src/aae/eval/` (`models.py`, `tasks.py`, `runner.py`, `__init__.py`) with 50 EN/RU benchmark tasks.
- [x] 2.3 Add `scripts/evaluate_agent.py` CLI runner and generate real baseline `EVALUATION.md`.
- [x] 2.4 Add `tests/unit/test_eval_suite.py` verifying task count, metrics, prompt-injection resistance, and executor timeout guard.

## 3. Verification, Archive & Docs
- [x] 3.1 Verify `ruff check .` and `pytest -q`.
- [x] 3.2 Archive `ai-evaluation` OpenSpec change and update `README.md` / `CHANGELOG.md`.
