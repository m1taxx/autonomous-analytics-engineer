# Tasks: Release Preparation (`v0.2.0-beta`)

- [ ] 1. Add E2E tests in `tests/e2e/test_full_pipeline_e2e.py` for SQL Editor allowlist, deny-by-default isolation, AI Insights deterministic fallback, and mocked Ollama provider.
- [ ] 2. Update `.github/workflows/ci.yml` with `concurrency`, native `ubuntu-24.04-arm` for `docker-arm64` (no QEMU), and scoped Buildx GHA cache; update `tests/unit/test_docker_config.py`.
- [ ] 3. Synchronize versions across `pyproject.toml`, `src/aae/__init__.py` (`0.2.0b0`), `frontend/package.json` (`0.2.0-beta`), and `frontend/src/App.test.tsx`.
- [ ] 4. Run backend (`ruff check .`, `pytest -q`, `pytest tests/e2e -v`) and frontend (`typecheck`, `test`, `build`, `audit`) checks.
- [ ] 5. Archive OpenSpec change `release-preparation`.
- [ ] 6. Create `CHANGELOG.md` and update `README.md` for `v0.2.0-beta`.
