import secrets

from app.auth import hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.version import read_app_version, read_commit_sha
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


def test_settings_about_reports_only_active_capabilities(monkeypatch):
    password = secrets.token_urlsafe(20)
    monkeypatch.setenv("PIPELINEGUARD_ENV", "production")
    monkeypatch.setenv("PIPELINEGUARD_LOOPBACK_ACCESS", "false")
    monkeypatch.setenv("PIPELINEGUARD_SERVE_DASHBOARD", "false")
    monkeypatch.setenv("PIPELINEGUARD_ALLOWED_HOSTS", "console.example.test")
    monkeypatch.setenv("PIPELINEGUARD_ALLOWED_ORIGINS", "https://console.example.test")
    monkeypatch.setenv("PIPELINEGUARD_JWT_SECRET", secrets.token_urlsafe(32))
    monkeypatch.setenv("PIPELINEGUARD_DASHBOARD_USERNAME", "operator")
    monkeypatch.setenv("PIPELINEGUARD_DASHBOARD_PASSWORD_HASH", hash_password(password))
    monkeypatch.setenv("PIPELINEGUARD_SCANNER_API_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test")
    monkeypatch.setenv("PIPELINEGUARD_COMMIT_SHA", "deadbeef1234")
    monkeypatch.setenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "")
    monkeypatch.setenv("GITHUB_TOKEN", "")
    monkeypatch.setenv("PIPELINEGUARD_ACCESS_ENABLED", "false")
    monkeypatch.setenv("PIPELINEGUARD_METRICS_ENABLED", "false")
    get_settings.cache_clear()
    read_app_version.cache_clear()
    read_commit_sha.cache_clear()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app, base_url="https://console.example.test", client=("127.0.0.1", 40000))
    try:
        unauth = client.get("/api/settings/about")
        assert unauth.status_code == 401

        login_resp = client.post(
            "/api/auth/login",
            headers={"Origin": "https://console.example.test", "X-PipelineGuard-CSRF": "1"},
            json={"username": "operator", "password": password, "browser_session": True},
        )
        assert login_resp.status_code == 200

        resp = client.get("/api/settings/about")
        assert resp.status_code == 200
        body = resp.json()
        assert body["version"] == "1.1.0"
        assert body["commit_sha"] == "deadbeef1234"
        assert body["environment"] == "production"
        assert body["database_backend"] == "postgresql"
        keys = {item["key"] for item in body["active_capabilities"]}
        assert {
            "workflow_scanning",
            "secrets_detection",
            "artifact_hash_verification",
            "audit_log",
        }.issubset(keys)
        assert "slack_alerts" not in keys
        assert "access_control" not in keys
        assert "prometheus_metrics" not in keys
        assert "github_token" not in keys
        assert all(item["active"] is True for item in body["active_capabilities"])

        monkeypatch.setenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T00/B00/XXX")
        monkeypatch.setenv("PIPELINEGUARD_ALERT_ENABLED", "true")
        get_settings.cache_clear()
        resp_with_slack = client.get("/api/settings/about")
        assert resp_with_slack.status_code == 200
        keys_with_slack = {item["key"] for item in resp_with_slack.json()["active_capabilities"]}
        assert "slack_alerts" in keys_with_slack
    finally:
        client.close()
        engine.dispose()
        read_commit_sha.cache_clear()
        get_settings.cache_clear()
