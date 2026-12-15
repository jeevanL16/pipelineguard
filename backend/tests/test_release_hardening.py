from __future__ import annotations

import json
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
from app.auth import SESSION_COOKIE, hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.migrations.r2_real_scans_and_demo import downgrade as r2_downgrade
from app.migrations.r2_real_scans_and_demo import upgrade as r2_upgrade
from app.models.audit_log import AuditLog
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.models.security_event import SecurityEvent
from app.services import repo_scanner
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

ORIGIN = "https://console.example.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}


def _build_test_app(monkeypatch, *, extra_env: dict[str, str] | None = None):
    password = secrets.token_urlsafe(24)
    scanner_token = secrets.token_urlsafe(32)
    env = {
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
        "PIPELINEGUARD_SCAN_ON_CONNECT": "false",
    }
    if extra_env:
        env.update(extra_env)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000), raise_server_exceptions=False)
    login_resp = client.post(
        "/api/auth/login",
        headers=CSRF,
        json={"username": "operator", "password": password, "browser_session": True},
    )
    assert login_resp.status_code == 200
    assert SESSION_COOKIE in client.cookies
    return client, engine, scanner_token


def test_security_event_indexes_and_r2_migration_idempotency():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    idx_names = {idx["name"] for idx in inspect(engine).get_indexes("security_events") if idx.get("name")}
    assert "ix_security_events_status" in idx_names
    assert "ix_security_events_created_at" in idx_names
    assert "ix_security_events_fingerprint" in idx_names

    # Downgrade then re-upgrade recreates indexes cleanly
    steps_down = r2_downgrade(engine, dry_run=False)
    assert any(s.column == "status" and s.action == "drop_index" for s in steps_down)
    steps_up = r2_upgrade(engine, dry_run=False)
    assert any(s.column == "status" and s.action == "create_index" for s in steps_up)
    assert any(s.column == "created_at" and s.action == "create_index" for s in steps_up)
    engine.dispose()


def test_list_endpoints_support_limit_offset_and_total_count(monkeypatch):
    client, engine, scanner_token = _build_test_app(monkeypatch)
    try:
        with Session(engine) as db:
            for i in range(1, 5):
                p = Pipeline(
                    pipeline_id=f"pipe-page-{i}",
                    name=f"Repo {i}",
                    repository=f"https://github.com/org/repo{i}",
                    branch="main",
                    status="ACTIVE",
                    is_demo=False,
                )
                db.add(p)
                db.flush()
                db.add(
                    PipelineRun(
                        run_id=f"run-page-{i}",
                        pipeline_id=p.id,
                        branch="main",
                        status="SUCCESS",
                        risk_score=10,
                        is_demo=False,
                    )
                )
                ev_id = f"EVT-PAGE-{i}"
                db.add(
                    SecurityEvent(
                        event_id=ev_id,
                        pipeline_id=p.pipeline_id,
                        source="workflow",
                        event_type="PG-WF-004",
                        severity="MEDIUM",
                        risk_score=50,
                        status="OPEN",
                        description=f"Finding {i}",
                        is_demo=False,
                    )
                )
                db.add(
                    AuditLog(
                        event_id=ev_id,
                        previous_status="OPEN",
                        new_status="INVESTIGATING",
                        actor="operator",
                        is_demo=False,
                    )
                )
            db.commit()

        for path in ("/api/pipelines", "/api/events", "/api/runs", "/api/audit-logs"):
            resp = client.get(f"{path}?limit=2&offset=1")
            assert resp.status_code == 200
            assert resp.headers.get("X-Total-Count") == "4"
            assert len(resp.json()) == 2

            bad_limit = client.get(f"{path}?limit=501")
            assert bad_limit.status_code == 422

        robots = client.get("/robots.txt")
        assert robots.status_code == 200
        assert "Disallow: /app" in robots.text
        assert "Disallow: /api" in robots.text
    finally:
        client.close()
        engine.dispose()
        get_settings.cache_clear()


def test_concurrent_pipeline_scans_single_flight_and_skip_duplicate_post(monkeypatch):
    client, engine, _ = _build_test_app(monkeypatch)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    fetch_calls = 0
    call_lock = threading.Lock()
    entered_branch = threading.Event()
    release_branch = threading.Event()

    def slow_handler(request: httpx.Request) -> httpx.Response:
        nonlocal fetch_calls
        path = request.url.path
        if path == "/repos/org/lock-repo":
            return httpx.Response(200, json={"default_branch": "main"})
        if path.endswith("/branches/main"):
            with call_lock:
                fetch_calls += 1
            entered_branch.set()
            release_branch.wait(timeout=3.0)
            return httpx.Response(200, json={"commit": {"sha": "abc1234567890def"}})
        return httpx.Response(404, json={"message": "Not found"})

    transport = httpx.MockTransport(slow_handler)
    try:
        with Session(engine) as db:
            db.add(
                Pipeline(
                    pipeline_id="pipe-lock-test",
                    name="Lock Test",
                    repository="https://github.com/org/lock-repo",
                    branch="main",
                    status="ACTIVE",
                    last_scan_status="never",
                    is_demo=False,
                )
            )
            db.commit()

        cfg = get_settings()

        def worker():
            with factory() as s:
                return repo_scanner.run_pipeline_scan_sync(
                    s, "pipe-lock-test", settings=cfg, transport_override=transport
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker)
            assert entered_branch.wait(timeout=3.0)

            # While active in-flight, POST /scan should NOT enqueue a duplicate background task
            dup_resp = client.post("/api/pipelines/pipe-lock-test/scan", headers=CSRF)
            assert dup_resp.status_code == 202
            assert dup_resp.json()["last_scan_status"] == "running"

            # Second concurrent worker hits single-flight lock and exits cleanly without calling GitHub
            f2 = pool.submit(worker)
            res2 = f2.result(timeout=3.0)
            assert res2 is not None

            release_branch.set()
            res1 = f1.result(timeout=3.0)
            assert res1 is not None
            assert res1.last_scan_status == "done"

        assert fetch_calls == 1
        with Session(engine) as db:
            assert db.query(PipelineRun).count() == 1
    finally:
        release_branch.set()
        client.close()
        engine.dispose()
        get_settings.cache_clear()


def test_unhandled_exception_returns_sanitized_json_500(monkeypatch):
    client, engine, _ = _build_test_app(monkeypatch)
    try:
        @client.app.get("/api/test-boom")  # type: ignore[union-attr]
        def _boom():
            raise RuntimeError("sensitive internal traceback info")

        resp = client.get("/api/test-boom")
        assert resp.status_code == 500
        body = json.loads(resp.text)
        assert body == {"detail": "Internal server error"}
        assert "sensitive internal traceback" not in resp.text
    finally:
        client.close()
        engine.dispose()
        get_settings.cache_clear()
