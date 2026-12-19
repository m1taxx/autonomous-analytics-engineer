"""Unit tests for FastAPI SPA static serving and traversal protection."""

from pathlib import Path

from fastapi.testclient import TestClient

from aae.api import create_app


def test_spa_serves_index_and_preserves_api_routes(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        '<!doctype html><html><body><div id="root">AAE</div></body></html>',
        encoding="utf-8",
    )
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")

    client = TestClient(create_app(frontend_dist_dir=dist_dir))

    root = client.get("/")
    assert root.status_code == 200
    assert 'id="root"' in root.text

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "console.log('ok');" in asset.text

    # Existing API routes remain untouched.
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Unknown API paths return 404 JSON rather than SPA index.html.
    missing_api = client.get("/api/v1/does-not-exist")
    assert missing_api.status_code == 404

    # Path traversal cannot read files outside dist_dir.
    traversal = client.get("/%2e%2e/secret.txt")
    assert "top-secret" not in traversal.text
