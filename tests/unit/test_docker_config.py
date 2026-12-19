"""Static security and configuration tests for Docker packaging files."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _read_text(filename: str) -> str:
    return (REPO_ROOT / filename).read_text(encoding="utf-8")


def test_dockerfile_hardening_and_healthcheck() -> None:
    content = _read_text("Dockerfile")
    assert "FROM python:3.12-slim" in content
    assert "--no-cache-dir" in content
    assert '".[api,orchestrator,viz,mcp]"' in content
    assert "curl" not in content.lower()
    assert "HEALTHCHECK" in content
    assert "urllib.request" in content
    assert "EXPOSE 8000" in content
    assert 'CMD ["uvicorn", "aae.api.app:app"' in content

    user_idx = content.index("USER aae")
    cmd_idx = content.index("CMD ")
    assert user_idx < cmd_idx


def test_dockerignore_excludes_sensitive_and_local_artifacts() -> None:
    lines = {
        line.strip()
        for line in _read_text(".dockerignore").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    required_entries = {
        ".venv/",
        ".git/",
        "tests/",
        "Microsoft/",
        ".env",
        ".env.*",
        "*.csv",
        "*.xlsx",
        "*.db",
        "*.sqlite",
        "*.sqlite3",
        "*.pem",
        "*.key",
        "out/",
        "reports/",
    }
    assert required_entries.issubset(lines)


def test_docker_compose_security_and_limits() -> None:
    data = yaml.safe_load(_read_text("docker-compose.yml"))
    api = data["services"]["api"]
    assert api["ports"] == ["127.0.0.1:8000:8000"]
    assert api["read_only"] is True
    assert "/tmp" in api["tmpfs"]
    assert "ALL" in api["cap_drop"]
    assert "no-new-privileges:true" in api["security_opt"]
    assert "cpus" in api
    assert "mem_limit" in api


def test_ci_includes_docker_amd64_and_arm64_jobs() -> None:
    data = yaml.safe_load(_read_text(".github/workflows/ci.yml"))
    jobs = data["jobs"]
    assert "docker" in jobs
    assert "docker-arm64" in jobs

    docker_steps = "\n".join(
        str(step.get("run", "")) for step in jobs["docker"]["steps"]
    )
    assert "docker build -t aae:ci ." in docker_steps
    assert "/health" in docker_steps
    assert "/api/v1/profile" in docker_steps

    arm64_steps = jobs["docker-arm64"]["steps"]
    assert any(
        step.get("with", {}).get("platforms") == "linux/arm64" for step in arm64_steps
    )
