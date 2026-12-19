# Design: Release Preparation (`v0.2.0-beta`)

## Scope & Constraints
- No changes to UI design, analytics calculations, or existing API response schemas.
- E2E tests stay 100% offline, deterministic, and independent of external APIs or a running Ollama daemon.

## Decisions
1. **Versioning**: Use PEP 440 `0.2.0b0` in `pyproject.toml` and `src/aae/__init__.py` (so FastAPI metadata and `/health` automatically report `0.2.0b0`), and SemVer `0.2.0-beta` in `frontend/package.json`.
2. **CI/CD**:
   - Add top-level `concurrency` with `cancel-in-progress: true` keyed by workflow and ref.
   - Replace `docker/setup-qemu-action@v3` on `docker-arm64` with native `runs-on: ubuntu-24.04-arm`.
   - Use `docker/setup-buildx-action@v3` and `docker/build-push-action@v6` with scoped `cache-from`/`cache-to: type=gha` for both `amd64` (`load: true`) and `arm64` builds.
3. **E2E tests**: Extend `tests/e2e/test_full_pipeline_e2e.py` with `test_sql_editor_allowlist_and_ai_insights_e2e` using `TestClient(create_app(...))` and synthetic SQLite/CSV assets.
4. **Docs**: Add `CHANGELOG.md` covering `v0.1.0-beta` and `v0.2.0-beta`, and refresh `README.md` status, known limitations, and test counts.
