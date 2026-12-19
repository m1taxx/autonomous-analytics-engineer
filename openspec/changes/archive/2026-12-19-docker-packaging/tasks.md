# Tasks: Docker Packaging

- [x] 1. Create `Dockerfile` with `python:3.12-slim`, `--no-cache-dir`, non-root user `aae`, and stdlib Python `HEALTHCHECK`.
- [x] 2. Create `.dockerignore` excluding `.venv`, `.git`, `tests`, `Microsoft`, `.env`, datasets, databases, keys, caches, and local reports.
- [x] 3. Create `docker-compose.yml` with loopback port binding, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges:true`, and CPU/RAM limits.
- [x] 4. Update `.github/workflows/ci.yml` with `docker` (AMD64 build + `/health` + synthetic CSV `/api/v1/profile`) and `docker-arm64` (QEMU/Buildx `linux/arm64` build) jobs.
- [x] 5. Add `tests/unit/test_docker_config.py` with static contract checks for Docker artifacts and CI workflow.
- [x] 6. Run `ruff check .` and `pytest -q`, then update `README.md` with Docker usage (start, stop, logs) after archiving.
