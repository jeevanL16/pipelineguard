from app.main import read_app_version
from fastapi.testclient import TestClient


def test_version_matches_pyproject(monkeypatch):
    from app.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    app = create_app()
    assert app.version == read_app_version()
    assert app.version == "1.0.0"

    client = TestClient(app, base_url="http://127.0.0.1")
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["version"] == "1.0.0"
