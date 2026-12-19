# docker-packaging Specification

## Purpose

TBD - created by archiving change docker-packaging. Update Purpose after archive.

## Requirements

### Requirement: Hardened Container Image
The repository SHALL provide a `Dockerfile` built on `python:3.12-slim` that installs `.[api,orchestrator,viz,mcp]` with `--no-cache-dir`, runs as a non-root user (`aae`), exposes port `8000`, defines a `HEALTHCHECK` using only the Python standard library (`urllib.request`) without installing `curl`, and launches `uvicorn aae.api.app:app --host 0.0.0.0 --port 8000`.

#### Scenario: Static image contract
- **WHEN** `Dockerfile` is inspected
- **THEN** it uses `python:3.12-slim`, passes `--no-cache-dir` to `pip install`, creates and switches to a non-root user before `CMD`, does not install `curl`, and defines a Python-based `HEALTHCHECK` against `http://127.0.0.1:8000/health`

### Requirement: Restricted Build Context
The repository SHALL provide a `.dockerignore` file that prevents local environments, secrets, datasets, databases, caches, and generated reports from entering the Docker build context.

#### Scenario: Sensitive and local files excluded
- **WHEN** `.dockerignore` is parsed
- **THEN** it excludes `.venv`, `.git`, `tests`, `Microsoft`, `.env`, `*.csv`, `*.xlsx`, `*.db`, `*.sqlite`, `*.sqlite3`, `*.pem`, `*.key`, and local report/output directories

### Requirement: Hardened Docker Compose Service
The repository SHALL provide a `docker-compose.yml` defining an `api` service bound only to `127.0.0.1:8000:8000` with `read_only: true`, `tmpfs` mounted at `/tmp`, `cap_drop: [ALL]`, `no-new-privileges:true`, and explicit CPU and memory limits.

#### Scenario: Secure local startup
- **WHEN** a user inspects or runs `docker compose up --build -d`
- **THEN** the `api` service runs with a read-only root filesystem, writable `/tmp`, dropped Linux capabilities, disabled privilege escalation, CPU/RAM limits, and loopback-only port binding

### Requirement: Multi-Architecture CI Smoke Verification
The repository CI workflow SHALL verify both AMD64 runtime behavior and ARM64 (Apple Silicon) image build compatibility on pull requests and pushes to `main`.

#### Scenario: AMD64 runtime smoke check
- **WHEN** the `docker` CI job runs on `ubuntu-latest`
- **THEN** it builds the image, runs the container with hardened flags, verifies `GET /health`, and verifies `POST /api/v1/profile` succeeds with a synthetic CSV

#### Scenario: ARM64 build verification
- **WHEN** the `docker-arm64` CI job runs on `ubuntu-latest`
- **THEN** it configures QEMU and Buildx and builds the image for `--platform linux/arm64` without pushing
