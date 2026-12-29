"""Missing API routes must 404 even when the frontend catch-all is mounted."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _stub_create_app_startup(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr("app.app_factory.run_migrations", lambda: None)
    monkeypatch.setattr("app.app_factory.init_db", lambda: None)
    monkeypatch.setattr("app.app_factory.check_migrations_status", lambda: (True, []))
    monkeypatch.setattr(settings, "OBSERVABILITY_ENABLED", False)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_AUTO_FROM_FRONTEND", False)
    monkeypatch.setattr(
        settings,
        "TRUSTED_HOSTS_FROM_ENV",
        ["testserver", "localhost", "127.0.0.1"],
    )
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_EXPLICIT", [])


def test_missing_voice_playground_routes_return_404_with_frontend_catchall(
    monkeypatch, tmp_path: Path
):
    frontend_dir = tmp_path / "frontend"
    frontend_dir.mkdir()
    (frontend_dir / "index.html").write_text("<html></html>", encoding="utf-8")

    from app.config import settings

    _stub_create_app_startup(monkeypatch)
    monkeypatch.setattr(settings, "FRONTEND_DIR", str(frontend_dir))

    from app.app_factory import _mount_frontend

    app = FastAPI()
    _mount_frontend(app)

    with TestClient(app) as client:
        playground = client.get("/api/v1/voice-playground/comparisons")
        blind_test = client.get("/api/v1/public/blind-tests/share-token")

    assert playground.status_code == 404
    assert playground.json()["detail"] == "Not found"
    assert blind_test.status_code == 404
    assert blind_test.json()["detail"] == "Not found"
