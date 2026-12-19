# Proposal: Release Preparation (`v0.2.0-beta`)

Before tagging `v0.2.0-beta`, Autonomous Analytics Engineer (AAE) needs final release hardening without changing the design, analytics core, or existing API contracts:

- **E2E coverage**: Add autonomous end-to-end tests covering the allowlisted read-only SQL Editor API, deny-by-default isolation, AI Insights deterministic fallback, and mocked Ollama summarization path.
- **CI/CD efficiency**: Add workflow `concurrency` cancellation, switch `docker-arm64` from QEMU emulation to native `ubuntu-24.04-arm`, and enable GitHub Actions Buildx caching (`type=gha`) on both Docker jobs.
- **Version synchronization**: Align Python package, FastAPI `/health`, and frontend package versions to `v0.2.0-beta` (`0.2.0b0` PEP 440 / `0.2.0-beta` SemVer).
- **Release documentation**: Create `CHANGELOG.md` and update `README.md` with current test counts, CI setup, and known limitations for `v0.2.0-beta`.
