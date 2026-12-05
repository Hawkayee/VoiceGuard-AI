"""The packaged dashboard must not bypass the existing API boundaries."""
import json

from fastapi.testclient import TestClient
import pytest

from examples.container_server import create_container_app


def test_static_dashboard_and_authenticated_api_share_origin(tmp_path, monkeypatch):
    static = tmp_path / "dist"
    static.mkdir()
    (static / "index.html").write_text("<html>synthetic dashboard</html>", encoding="utf-8")
    monkeypatch.setenv("VOICEGUARD_STATIC_DIR", str(static))
    monkeypatch.setenv("VOICEGUARD_DB_PATH", str(tmp_path / "store.sqlite3"))
    monkeypatch.setenv("VOICEGUARD_ENVIRONMENT", "development")
    monkeypatch.setenv("VOICEGUARD_API_CREDENTIALS", json.dumps([{"token": "x" * 32, "tenant": "tenant_demo", "principal": "test", "role": "admin"}]))
    with TestClient(create_container_app()) as client:
        assert client.get("/").status_code == 200
        assert "synthetic dashboard" in client.get("/").text
        assert client.get("/v1/session").status_code == 401
        assert client.get("/v1/session", headers={"Authorization": "Bearer " + "x" * 32}).json()["role"] == "admin"
        assert client.get("/health/ready").status_code == 200


def test_missing_frontend_is_a_startup_error(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICEGUARD_STATIC_DIR", str(tmp_path / "missing"))
    with pytest.raises(RuntimeError, match="Built frontend missing"):
        create_container_app()
