import secrets

import pytest
from app.auth import SESSION_COOKIE, create_access_token, hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ORIGIN = "https://console.example.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}
PIPELINE = {"pipeline_id": "pipe-security-test", "name": "O'Reilly <strong>Tools</strong>"}
FINDING = {
    "event_id": "finding-1", "pipeline_id": PIPELINE["pipeline_id"], "source": "scanner",
    "event_type": "workflow_finding", "severity": "HIGH", "description": "Review <em>literal</em> text",
}


@pytest.fixture
def console(monkeypatch):
    password = secrets.token_urlsafe(24)
    scanner_token = secrets.token_urlsafe(32)
    for name, value in {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
        "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def test_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000))
    yield client, password, scanner_token
    client.close()
    engine.dispose()
    get_settings.cache_clear()


def sign_in(client, password):
    return client.post(
        "/api/auth/login", headers=CSRF,
        json={"username": "operator", "password": password, "browser_session": True},
    )


def test_cookie_session_rotates_and_revokes_on_logout(console):
    client, password, _ = console
    assert client.get("/api/pipelines").status_code == 401
    first = sign_in(client, password)
    assert first.status_code == 200
    assert "access_token" not in first.json()
    assert {"httponly", "secure", "samesite=strict"} <= set(first.headers["set-cookie"].lower().split("; "))
    first_cookie = client.cookies.get(SESSION_COOKIE)

    assert sign_in(client, password).status_code == 200
    current_cookie = client.cookies.get(SESSION_COOKIE)
    assert first_cookie != current_cookie
    assert client.get("/api/pipelines", headers={"Cookie": f"{SESSION_COOKIE}={first_cookie}"}).status_code == 401
    assert client.get("/api/auth/session").json() == {"authenticated": True, "development_access": False}
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers=CSRF).status_code == 200
    assert client.get("/api/pipelines", headers={"Cookie": f"{SESSION_COOKIE}={current_cookie}"}).status_code == 401


def test_roles_objects_schema_and_audit(console):
    client, password, token = console
    scanner = {"Authorization": f"Bearer {token}"}
    record = f"/api/pipelines/{PIPELINE['pipeline_id']}"
    assert client.get(record, headers=scanner).status_code == 401
    assert client.post("/api/pipelines", headers=scanner, json=PIPELINE).status_code == 401
    assert client.post("/api/events", headers=scanner, json=FINDING).status_code == 201
    assert client.patch("/api/events/finding-1/status", headers=scanner, json={"status": "RESOLVED"}).status_code == 401
    other_subject = {"Authorization": f"Bearer {create_access_token('different-operator')}"}
    assert client.get(record, headers=other_subject).status_code == 401

    assert sign_in(client, password).status_code == 200
    assert client.post("/api/pipelines", json=PIPELINE).status_code == 403
    assert client.post("/api/pipelines", headers=CSRF, json={**PIPELINE, "owner": "unspecified"}).status_code == 422
    assert client.post("/api/pipelines", headers=CSRF, json=PIPELINE).status_code == 201
    assert client.get(record).json()["name"] == PIPELINE["name"]
    assert client.get("/api/pipelines/missing-pipeline").status_code == 404
    assert client.get("/api/pipelines/invalid%20identifier").status_code == 422
    assert client.post("/api/events", headers=CSRF, json=FINDING).status_code == 401
    assert client.get("/api/events").json()[0]["description"] == FINDING["description"]

    change = {"status": "RESOLVED"}
    assert client.patch("/api/events/finding-1/status", headers=CSRF, json=change).status_code == 200
    assert client.patch("/api/events/finding-1/status", headers=CSRF, json=change).status_code == 200
    assert len(client.get("/api/audit-logs").json()) == 1


def test_production_headers_and_request_limits(console):
    client, _, _ = console
    for path in ("/.env", "/.git", "/database.sql", "/docs", "/openapi.json"):
        assert client.get(path).status_code == 404
    assert client.get("/.well-known/security.txt").status_code == 200
    response = client.get("/api/pipelines")
    assert response.headers["x-robots-tag"] == "noindex, nofollow"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["strict-transport-security"] == "max-age=31536000"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/api/health", headers={"Host": "other.example.test"}).status_code == 400
    assert client.get("/api/health", headers={"Origin": "https://other.example.test"}).headers.get("access-control-allow-origin") is None
    assert client.post("/api/events", content=b" " * 65_537).status_code == 413
    assert client.post("/api/events", content=iter([b" " * 40_000, b" " * 40_000])).status_code == 413
    assert client.post("/api/events", content="plain input").status_code == 415
    assert client.post("/api/auth/login", headers={"Origin": "https://other.example.test"},
                       json={"username": "operator", "password": "invalid"}).status_code == 403


def test_login_rate_limit_without_reflecting_credentials(console):
    client, _, _ = console
    for _ in range(8):
        response = client.post("/api/auth/login", json={"username": "operator"})
        assert response.status_code == 422
        assert response.json() == {"detail": "Invalid request data"}
    limited = client.post("/api/auth/login", json={"username": "operator"})
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"


def test_production_dashboard_index_headers(console, monkeypatch, tmp_path):
    monkeypatch.setattr("app.main.DASHBOARD", tmp_path)
    get_settings().serve_dashboard = True
    dist = tmp_path / "dist"
    for name in ("assets", "fonts", "images"):
        (dist / name).mkdir(parents=True)
    (dist / "index.html").write_text("<html><head></head><body>Dashboard</body></html>", encoding="utf-8")
    (dist / "assets" / ".env").write_text("test fixture", encoding="utf-8")

    client = TestClient(create_app(), base_url=ORIGIN)
    try:
        public = client.get("/")
        private = client.get("/app/findings")
        assert public.status_code == private.status_code == 200
        assert "noindex" not in public.text
        assert '<meta name="robots" content="noindex, nofollow">' in private.text
        assert private.headers["x-robots-tag"] == "noindex, nofollow"
        assert "script-src 'self';" in private.headers["content-security-policy"]
        assert client.get("/assets/.env").status_code == 404
    finally:
        client.close()
