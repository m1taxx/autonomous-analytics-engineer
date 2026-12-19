# Design: Docker Packaging

## Base Image and Layering
- Use `python:3.12-slim` to match the CI baseline and minimize image size.
- Set `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, and `PIP_DISABLE_PIP_VERSION_CHECK=1`.
- Copy `pyproject.toml`, `README.md`, and `src/` before running `pip install --no-cache-dir ".[api,orchestrator,viz,mcp]"`. No pip cache is retained in the image layer.
- Do not install `curl` or extra OS packages; the container `HEALTHCHECK` runs a one-line Python `urllib.request.urlopen` check against the local `/health` endpoint on port `8000` with a 3-second timeout.

## Runtime Security
- Create a dedicated system user/group `aae` (no login shell, no home directory required) and switch to `USER aae` before `CMD`.
- `docker-compose.yml` enforces:
  - loopback-only port mapping (`127.0.0.1:8000:8000`),
  - `read_only: true` root filesystem,
  - writable `tmpfs: [/tmp]` (for FastAPI upload temporary files and Python runtime temp usage),
  - `cap_drop: [ALL]`,
  - `security_opt: ["no-new-privileges:true"]`,
  - explicit resource limits (`cpus: "1.0"`, `mem_limit: 1g`).

## Build Context Hygiene (`.dockerignore`)
Exclude virtualenvs, VCS metadata, tests, Windows PowerShell cache artifacts (`Microsoft/`), Python caches, environment files (`.env`, `.env.*`), datasets (`*.csv`, `*.xlsx`, `*.db`, `*.sqlite`, `*.sqlite3`), secrets/keys (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`), and local output/report directories (`out/`, `reports/`, `*.html`).

## CI Verification
- **`docker` job (`ubuntu-latest`)**:
  1. `docker build -t aae:ci .`
  2. Run container detached with read-only rootfs, `/tmp` tmpfs, `cap-drop=ALL`, `no-new-privileges`, memory/CPU limits, and port `127.0.0.1:8000:8000`.
  3. Poll the `/health` endpoint until HTTP 200 and verify `"status": "ok"`.
  4. POST a synthetic CSV to `/api/v1/profile` and verify HTTP 200 plus expected `row_count` and `column_count` in the JSON response.
  5. Stop/remove the container in an `if: always()` cleanup step (dumping logs on failure).
- **`docker-arm64` job (`ubuntu-latest`)**:
  1. Set up QEMU (`docker/setup-qemu-action@v3`) and Buildx (`docker/setup-buildx-action@v3`).
  2. Build `--platform linux/arm64` via `docker/build-push-action@v6` with `push: false` and `load: false` to confirm all Python dependencies install and the image builds cleanly for Apple Silicon.

## Static Unit Tests
Because Docker may not be installed on every developer workstation, `tests/unit/test_docker_config.py` validates key security and configuration invariants directly against `Dockerfile`, `.dockerignore`, `docker-compose.yml`, and `.github/workflows/ci.yml`.
