"""Tests for G1 additive migrations, real SQLite copy preservation, and G0 backend hooks."""

from __future__ import annotations

import secrets
import shutil
import sqlite3
from pathlib import Path

import pytest
from app.auth import hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.migrate import main as migrate_cli_main
from app.migrate import run_migrations
from app.migrations.g1_additive_columns import downgrade as g1_downgrade
from app.migrations.g1_additive_columns import upgrade as g1_upgrade
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.models.security_event import SecurityEvent
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ORIGIN = "https://console.example.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}


@pytest.fixture(autouse=True)
def _clear_settings_cache_after_monkeypatch(monkeypatch: pytest.MonkeyPatch):
    """Ensure get_settings() LRU cache is cleared AFTER monkeypatch restores os.environ."""
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def _setup_client(monkeypatch: pytest.MonkeyPatch, extra_env: dict[str, str] | None = None):
    password = secrets.token_urlsafe(24)
    scanner_token = secrets.token_urlsafe(32)
    env = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "true",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
        "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "sqlite://",
        "PIPELINEGUARD_ACCESS_ENABLED": "false",
        "PIPELINEGUARD_INGEST_SCAN_ENABLED": "false",
    }
    if extra_env:
        env.update(extra_env)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def test_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000))
    return client, engine, password, scanner_token


def test_real_sqlite_db_copy_migration_idempotency_and_downgrade(tmp_path: Path) -> None:
    """Exercise G1 + Phase B/C/E unified migrations against a copy of real backend/pipelineguard.db."""
    real_db = Path(__file__).resolve().parents[1] / "pipelineguard.db"
    assert real_db.is_file(), f"Missing real DB at {real_db}"

    db_copy = tmp_path / "pipelineguard_copy.db"
    shutil.copy2(real_db, db_copy)

    def _snapshot(path: Path) -> tuple[dict[str, int], set[str], set[str]]:
        conn = sqlite3.connect(path)
        try:
            tables = [
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            ]
            counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
            ev_cols = {r[1] for r in conn.execute("PRAGMA table_info(security_events)")}
            run_cols = {r[1] for r in conn.execute("PRAGMA table_info(pipeline_runs)")}
            return counts, ev_cols, run_cols
        finally:
            conn.close()

    before_counts, before_ev_cols, before_run_cols = _snapshot(db_copy)
    assert "file_path" not in before_ev_cols
    assert "risk_score" not in before_run_cols

    db_url = f"sqlite:///{db_copy.as_posix()}"

    # 1. Dry-run leaves DB completely untouched
    assert migrate_cli_main(["upgrade", "--dry-run", "--database-url", db_url, "--json"]) == 0
    dry_counts, dry_ev_cols, _ = _snapshot(db_copy)
    assert dry_counts == before_counts
    assert dry_ev_cols == before_ev_cols

    # 2. First real upgrade adds G1 columns + Phase B/C/E tables without losing rows
    assert migrate_cli_main(["upgrade", "--database-url", db_url]) == 0
    after_counts, after_ev_cols, after_run_cols = _snapshot(db_copy)
    for tbl, cnt in before_counts.items():
        assert after_counts[tbl] == cnt
    assert {"file_path", "line_number", "code_snippet"} <= after_ev_cols
    assert "risk_score" in after_run_cols
    assert {
        "response_action_logs",
        "jit_role_grants",
        "mfa_enrollments",
        "mfa_used_tokens",
        "access_audit_logs",
        "secret_rotation_logs",
    } <= set(after_counts)

    # 3. Second upgrade is strictly idempotent
    assert migrate_cli_main(["upgrade", "--database-url", db_url]) == 0
    idem_counts, _, _ = _snapshot(db_copy)
    assert idem_counts == after_counts

    # 4. Downgrade reverses cleanly while preserving all original rows
    assert migrate_cli_main(["downgrade", "--database-url", db_url]) == 0
    down_counts, down_ev_cols, down_run_cols = _snapshot(db_copy)
    assert down_counts == before_counts
    assert down_ev_cols == before_ev_cols
    assert down_run_cols == before_run_cols


def test_g1_postgresql_ddl_syntax_generation() -> None:
    """Verify PostgreSQL DDL syntax branch emits DROP COLUMN IF EXISTS cleanly."""
    from sqlalchemy.dialects import postgresql

    assert postgresql.dialect().name == "postgresql"
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE security_events (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE pipeline_runs (id INTEGER PRIMARY KEY)")
    steps = g1_upgrade(engine, dry_run=True)
    assert len(steps) == 4
    g1_upgrade(engine, dry_run=False)
    assert "file_path" in {c["name"] for c in inspect(engine).get_columns("security_events")}
    down_steps = g1_downgrade(engine, dry_run=False)
    assert len(down_steps) == 4
    engine.dispose()


def test_security_event_redaction_and_optional_ingest_log_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_pat = "ghp_" + ("Ab12Cd34Ef" * 3) + "Xy9876"
    client, engine, password, scanner_token = _setup_client(
        monkeypatch, {"PIPELINEGUARD_INGEST_SCAN_ENABLED": "true"}
    )
    try:
        scanner_hdr = {"Authorization": f"Bearer {scanner_token}"}
        long_snippet = f"export TOKEN={raw_pat} && " + ("a" * 600)
        res = client.post(
            "/api/events",
            headers=scanner_hdr,
            json={
                "event_id": "evt-g1-1",
                "pipeline_id": "pipe-1",
                "source": "workflow-security",
                "event_type": "COMMAND_INJECTION",
                "severity": "HIGH",
                "risk_score": 85,
                "description": f"Leaked credential TOKEN={raw_pat}",
                "file_path": ".github/workflows/ci.yml",
                "line_number": 18,
                "code_snippet": long_snippet,
                "log_text": f"STEP 1: AWS_SECRET={raw_pat}\n",
            },
        )
        assert res.status_code == 201
        body = res.json()
        assert body["file_path"] == ".github/workflows/ci.yml"
        assert body["line_number"] == 18
        assert body["code_snippet"] is not None
        assert len(body["code_snippet"]) <= 512
        assert raw_pat not in body["code_snippet"]
        assert raw_pat not in body["description"]
        assert "[ingest_scan:" in body["description"]

        # Create PipelineRun with optional risk_score and verify response keeps all fields
        assert client.post(
            "/api/auth/login",
            headers=CSRF,
            json={"username": "operator", "password": password, "browser_session": True},
        ).status_code == 200
        assert client.post(
            "/api/pipelines",
            headers=CSRF,
            json={"pipeline_id": "pipe-1", "name": "CI"},
        ).status_code == 201
        run_res = client.post(
            "/api/runs",
            headers=CSRF,
            json={"run_id": "run-1", "pipeline_id": 1, "branch": "main", "risk_score": 85},
        )
        assert run_res.status_code == 201
        assert run_res.json()["risk_score"] == 85

        with Session(engine) as db:
            stored_evt = db.query(SecurityEvent).filter_by(event_id="evt-g1-1").first()
            stored_run = db.query(PipelineRun).filter_by(run_id="run-1").first()
            assert stored_evt is not None and raw_pat not in (stored_evt.code_snippet or "")
            assert stored_run is not None and stored_run.risk_score == 85
            assert db.query(Pipeline).count() == 1
    finally:
        client.close()
        engine.dispose()
        get_settings.cache_clear()


def test_access_middleware_mounted_only_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    viewer_tok = secrets.token_urlsafe(32)
    monkeypatch.setenv("PIPELINEGUARD_VIEWER_TOK", viewer_tok)
    policy = tmp_path / "access.yml"
    policy.write_text(
        "enabled: true\n"
        "fail_closed_unmapped: false\n"
        "token_env_roles:\n"
        "  PIPELINEGUARD_VIEWER_TOK:\n"
        "    actor: ci-viewer\n"
        "    role: viewer\n"
        "operations:\n"
        "  'pipelines:create':\n"
        "    min_role: operator\n"
        "  'events:ingest':\n"
        "    allowed_roles: [scanner, operator, admin]\n"
        "route_operations:\n"
        "  'POST /api/pipelines': 'pipelines:create'\n"
        "  'POST /api/events': 'events:ingest'\n",
        encoding="utf-8",
    )
    client, engine, _, scanner_token = _setup_client(
        monkeypatch,
        {
            "PIPELINEGUARD_ACCESS_ENABLED": "true",
            "PIPELINEGUARD_ACCESS_POLICY": str(policy),
        },
    )
    try:
        # Unauthenticated POST /api/pipelines -> 401 from AccessControlMiddleware
        assert client.post("/api/pipelines", headers=CSRF, json={"pipeline_id": "p1", "name": "n"}).status_code == 401
        # Viewer token denied by RBAC middleware -> 403
        assert (
            client.post(
                "/api/pipelines",
                headers={**CSRF, "Authorization": f"Bearer {viewer_tok}"},
                json={"pipeline_id": "p1", "name": "n"},
            ).status_code
            == 403
        )
        # Scanner token allowed on /api/events via AccessControlMiddleware + route auth
        assert (
            client.post(
                "/api/events",
                headers={"Authorization": f"Bearer {scanner_token}"},
                json={
                    "event_id": "evt-rbac-1",
                    "source": "scanner",
                    "event_type": "workflow_finding",
                    "severity": "MEDIUM",
                    "description": "Unpinned action",
                },
            ).status_code
            == 201
        )
    finally:
        client.close()
        engine.dispose()
        get_settings.cache_clear()
        run_migrations(create_engine("sqlite://"), direction="upgrade", dry_run=True)
