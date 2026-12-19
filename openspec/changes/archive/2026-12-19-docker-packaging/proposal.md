# Proposal: Docker Packaging

## Why
Running Autonomous Analytics Engineer (AAE) across Windows, Linux, and macOS (including Apple Silicon / ARM64) currently requires local Python environment setup. A hardened container image and Docker Compose configuration provide reproducible startup, consistent runtime isolation, and CI-verified multi-architecture builds (`linux/amd64` and `linux/arm64`).

## What Changes
- Add a hardened `Dockerfile` based on `python:3.12-slim` installing `.[api,orchestrator,viz,mcp]` with `--no-cache-dir`, running as a non-root user (`aae`), and checking `/health` via Python's standard library (`urllib.request`) without installing `curl`.
- Add `.dockerignore` excluding `.venv`, `.git`, `tests`, `Microsoft`, caches, `.env`, `*.db`, `*.sqlite`, `*.sqlite3`, `*.csv`, `*.xlsx`, private keys/certificates, and local reports.
- Add `docker-compose.yml` running the `api` service bound to `127.0.0.1:8000:8000` with `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, and explicit CPU/RAM limits.
- Extend `.github/workflows/ci.yml` with:
  - an `ubuntu-latest` Docker job building the `linux/amd64` image, verifying `/health`, and executing a real `POST /api/v1/profile` request against a synthetic CSV;
  - an `arm64` build verification job using `docker/setup-qemu-action` and `docker/setup-buildx-action` to confirm `linux/arm64` (Apple Silicon) dependency installation and image build succeed.
- Add `tests/unit/test_docker_config.py` verifying Dockerfile, `.dockerignore`, `docker-compose.yml`, and CI workflow security/configuration contracts statically.
- Update `README.md` with Docker startup, stop, and log inspection instructions.

## Out of Scope
- Kubernetes manifests, Airflow, PostgreSQL service containers, and cloud deployment.
- Changing any existing analytical, REST API, orchestrator, visualization, or MCP runtime behavior.
