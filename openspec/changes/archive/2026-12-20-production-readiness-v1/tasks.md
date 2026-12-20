## 1. Specification
- [x] 1.1 Add `production-readiness-v1` OpenSpec change and validate with `--strict`.

## 2. Audit Tests & Version Alignment
- [x] 2.1 Add `tests/unit/test_v1_readiness.py` covering determinism, edge cases, reference math parity, SQL blocking, and LLM redaction.
- [x] 2.2 Bump Python/API and frontend versions to `1.0.0` and update health version assertions.

## 3. Documentation Suite
- [x] 3.1 Add `ARCHITECTURE.md`, `SECURITY.md`, `CONTRIBUTING.md`, and `DEMO.md`.
- [x] 3.2 Update `CHANGELOG.md` and `README.md` for `v1.0.0` (including macOS ARM64 Docker note).

## 4. Verification & Archive
- [x] 4.1 Verify `ruff check .`, `pytest -q`, `npm.cmd run typecheck`, `npm.cmd test`, and `npm.cmd run build`.
- [x] 4.2 Archive `production-readiness-v1` OpenSpec change.
