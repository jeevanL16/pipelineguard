import secrets

import pytest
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
    operator_token = secrets.token_urlsafe(32)
    scanner_token = secrets.token_urlsafe(32)
    for name, value in {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": operator_token,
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
    yield client, operator_token, scanner_token
    client.close()
    engine.dispose()
    get_settings.cache_clear()


def test_public_dashboard_and_removed_login(console):
    client, _, _ = console
    assert client.get("/api/pipelines").status_code == 200
    assert client.get("/api/events").status_code == 200
    assert client.get("/api/runs").status_code == 200
    assert client.get("/api/audit-logs").status_code == 200
    assert client.get("/api/auth/session").json() == {
        "authenticated": False,
        "development_access": False,
    }
    assert client.post("/api/auth/login", json={"username": "operator", "password": "anything"}).status_code == 404
    assert client.post("/api/auth/logout").status_code == 404
    assert not client.cookies


def test_roles_objects_schema_and_audit(console):
    client, operator_token, scanner_token = console
    scanner = {"Authorization": f"Bearer {scanner_token}"}
    operator = {"Authorization": f"Bearer {operator_token}", **CSRF}
    record = f"/api/pipelines/{PIPELINE['pipeline_id']}"
    assert client.get(record, headers=scanner).status_code == 404
    assert client.post("/api/pipelines", headers=scanner, json=PIPELINE).status_code == 401
    assert client.post("/api/events", headers=scanner, json=FINDING).status_code == 201
    assert client.patch("/api/events/finding-1/status", headers=scanner, json={"status": "RESOLVED"}).status_code == 401
    assert client.post("/api/pipelines", json=PIPELINE).status_code == 401
    assert client.post("/api/pipelines", headers=operator, json={**PIPELINE, "owner": "unspecified"}).status_code == 422
    assert client.post("/api/pipelines", headers=operator, json=PIPELINE).status_code == 201
    public_pipeline = client.get(record).json()
    assert public_pipeline["name"] == PIPELINE["name"]
    assert public_pipeline["repository"] is None and public_pipeline["branch"] is None
    assert client.get(record, headers=operator).json()["name"] == PIPELINE["name"]
    assert client.get("/api/pipelines/missing-pipeline").status_code == 404
    assert client.get("/api/pipelines/invalid%20identifier").status_code == 422
    assert client.post("/api/events", headers=CSRF, json=FINDING).status_code == 401
    public_finding = next(item for item in client.get("/api/events").json() if item["event_id"] == "finding-1")
    assert public_finding["description"] == "Finding details require operator access."
    assert public_finding["file_path"] is None and public_finding["code_snippet"] is None
    operator_finding = next(
        item for item in client.get("/api/events", headers=operator).json()
        if item["event_id"] == "finding-1"
    )
    assert operator_finding["description"] == FINDING["description"]

    # Operator token must not authorize scanner-only event ingestion
    assert client.post("/api/events", headers=operator, json={**FINDING, "event_id": "finding-op-blocked"}).status_code == 401

    # Public pipeline runs hide branch names while preserving run status/metadata
    assert client.post(
        "/api/runs",
        headers=operator,
        json={"run_id": "run-branch-check", "pipeline_id": 1, "branch": "secret-feature-branch", "status": "SUCCESS"},
    ).status_code == 201
    pub_run = client.get("/api/runs/run-branch-check").json()
    assert pub_run["branch"] is None and pub_run["status"] == "SUCCESS"
    op_run = client.get("/api/runs/run-branch-check", headers=operator).json()
    assert op_run["branch"] == "secret-feature-branch"

    leaked_value = "operator-token-value-that-must-not-be-public"
    legacy_finding = {
        **FINDING,
        "event_id": "finding-legacy-secret",
        "description": f"Authorization: Bearer {leaked_value}",
        "code_snippet": f"TOKEN={leaked_value}",
    }
    assert client.post("/api/events", headers=scanner, json=legacy_finding).status_code == 201
    public_legacy = next(
        item for item in client.get("/api/events").json()
        if item["event_id"] == "finding-legacy-secret"
    )
    operator_legacy = next(
        item for item in client.get("/api/events", headers=operator).json()
        if item["event_id"] == "finding-legacy-secret"
    )
    assert leaked_value not in public_legacy["description"]
    assert leaked_value not in (public_legacy["code_snippet"] or "")
    assert leaked_value not in operator_legacy["description"]
    assert leaked_value not in (operator_legacy["code_snippet"] or "")

    change = {"status": "RESOLVED"}
    assert client.patch("/api/events/finding-1/status", headers=CSRF, json=change).status_code == 401
    assert client.patch("/api/events/finding-1/status", headers=operator, json=change).status_code == 200
    assert client.patch("/api/events/finding-1/status", headers=operator, json=change).status_code == 200
    assert len(client.get("/api/audit-logs").json()) == 1


def test_production_headers_and_request_limits(console):
    client, operator_token, _ = console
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
    assert client.post("/api/pipelines", headers={"Authorization": "Bearer " + "x" * 32, **CSRF},
                       json=PIPELINE).status_code == 401
    wrong_origin = client.post(
        "/api/pipelines",
        headers={
            "Authorization": f"Bearer {operator_token}",
            "Origin": "https://other.example.test",
            "X-PipelineGuard-CSRF": "1",
        },
        json={"pipeline_id": "pipe-wrong-origin", "name": "Blocked Origin"},
    )
    assert wrong_origin.status_code == 403
    assert client.get("/api/pipelines/pipe-wrong-origin").status_code == 404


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
