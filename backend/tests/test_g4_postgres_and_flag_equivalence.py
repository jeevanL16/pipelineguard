"""Tests for G4 PostgreSQL live migration + old-DB startup path + SQLite default check."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets

import httpx
import pytest
from app.auth import hash_password
from app.config import get_settings
from app.database import Base
from app.integrations import ensure_g1_schema_preflight
from app.migrate import main as migrate_cli_main
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker


def test_sqlite_remains_default_when_database_url_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PIPELINEGUARD_ENV", "development")
    get_settings.cache_clear()
    try:
        assert get_settings().database_url.startswith("sqlite:///")
    finally:
        get_settings.cache_clear()


def test_postgres_live_upgrade_downgrade_and_old_db_preflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Runs against live PostgreSQL when PIPELINEGUARD_TEST_POSTGRES_URL is provided (e.g. in CI)."""
    pg_url = os.getenv("PIPELINEGUARD_TEST_POSTGRES_URL", "").strip()
    if not pg_url:
        pytest.skip("PostgreSQL service URL not configured (runs in CI postgres-integration job)")

    engine = create_engine(pg_url, pool_pre_ping=True)
    assert engine.dialect.name == "postgresql"

    import app.database as db_mod
    import app.main as main_mod

    password = secrets.token_urlsafe(24)
    origin = "https://pg.example.test"
    csrf = {"Origin": origin, "X-PipelineGuard-CSRF": "1"}

    try:
        # Clean slate, then create legacy pre-G1 PostgreSQL tables and seed existing rows
        with engine.begin() as conn:
            for tbl in (
                "secret_rotation_logs",
                "access_audit_logs",
                "mfa_used_tokens",
                "mfa_enrollments",
                "jit_role_grants",
                "response_action_logs",
                "audit_logs",
                "dashboard_sessions",
                "security_events",
                "pipeline_runs",
                "pipelines",
            ):
                conn.execute(text(f"DROP TABLE IF EXISTS {tbl} CASCADE"))

            conn.execute(
                text(
                    "CREATE TABLE pipelines ("
                    "id SERIAL PRIMARY KEY, pipeline_id VARCHAR(100) UNIQUE NOT NULL, "
                    "name VARCHAR(255) NOT NULL, repository VARCHAR(500), branch VARCHAR(255), "
                    "status VARCHAR(50) NOT NULL DEFAULT 'ACTIVE', "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE pipeline_runs ("
                    "id SERIAL PRIMARY KEY, run_id VARCHAR(100) UNIQUE NOT NULL, "
                    "pipeline_id INTEGER NOT NULL REFERENCES pipelines(id) ON DELETE CASCADE, "
                    "branch VARCHAR(255), status VARCHAR(50) NOT NULL DEFAULT 'QUEUED', "
                    "started_at TIMESTAMPTZ, completed_at TIMESTAMPTZ, "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE security_events ("
                    "id SERIAL PRIMARY KEY, event_id VARCHAR(100) UNIQUE NOT NULL, "
                    "pipeline_id VARCHAR(100), source VARCHAR(100) NOT NULL, "
                    "event_type VARCHAR(100) NOT NULL, severity VARCHAR(20) NOT NULL, "
                    "risk_score INTEGER NOT NULL DEFAULT 0, status VARCHAR(30) NOT NULL DEFAULT 'OPEN', "
                    "description TEXT NOT NULL, timestamp TIMESTAMPTZ, "
                    "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO pipelines (pipeline_id, name, repository, branch, status) "
                    "VALUES ('legacy-pg-pipe', 'Legacy PG Pipe', 'https://github.com/acme/app', 'main', 'ACTIVE')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO pipeline_runs (run_id, pipeline_id, branch, status) "
                    "VALUES ('legacy-pg-run', 1, 'main', 'SUCCESS')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO security_events (event_id, pipeline_id, source, event_type, severity, risk_score, status, description) "
                    "VALUES ('legacy-pg-evt', 'legacy-pg-pipe', 'workflow-security', 'CURL_PIPE_SHELL', 'HIGH', 80, 'OPEN', 'Legacy PG finding line 5: curl | bash')"
                )
            )

        # Configure app against Postgres and verify startup G1 preflight upgrades cleanly without losing old rows
        for k, v in {
            "PIPELINEGUARD_ENV": "production",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
            "PIPELINEGUARD_SERVE_DASHBOARD": "false",
            "PIPELINEGUARD_ALLOWED_HOSTS": "pg.example.test",
            "PIPELINEGUARD_ALLOWED_ORIGINS": origin,
            "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
            "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
            "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
            "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
            "DATABASE_URL": pg_url,
        }.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()

        pg_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        monkeypatch.setattr(db_mod, "engine", engine)
        monkeypatch.setattr(db_mod, "SessionLocal", pg_session)
        monkeypatch.setattr(main_mod, "engine", engine)

        app = main_mod.create_app()
        with TestClient(app, base_url=origin, client=("127.0.0.1", 40000)) as client:
            assert (
                client.post(
                    "/api/auth/login",
                    headers=csrf,
                    json={"username": "operator", "password": password, "browser_session": True},
                ).status_code
                == 200
            )
            evts = client.get("/api/events")
            runs = client.get("/api/runs")
            assert evts.status_code == 200 and len(evts.json()) == 1
            assert evts.json()[0]["event_id"] == "legacy-pg-evt"
            assert evts.json()[0]["file_path"] is None
            assert runs.status_code == 200 and len(runs.json()) == 1
            assert runs.json()[0]["run_id"] == "legacy-pg-run"
            assert runs.json()[0]["risk_score"] is None

        # Full CLI upgrade -> idempotent re-run -> dry-run -> downgrade --yes on Postgres
        assert migrate_cli_main(["upgrade", "--database-url", pg_url]) == 0
        assert migrate_cli_main(["upgrade", "--database-url", pg_url]) == 0
        insp = inspect(engine)
        assert {"response_action_logs", "jit_role_grants", "secret_rotation_logs"} <= set(insp.get_table_names())

        assert migrate_cli_main(["downgrade", "--yes", "--database-url", pg_url]) == 0
        insp_after = inspect(engine)
        assert "response_action_logs" not in set(insp_after.get_table_names())
        assert "file_path" not in {c["name"] for c in insp_after.get_columns("security_events")}
        assert "risk_score" not in {c["name"] for c in insp_after.get_columns("pipeline_runs")}

        # Old rows remain intact after full upgrade/downgrade cycle
        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM security_events")).scalar() == 1
            assert conn.execute(text("SELECT COUNT(*) FROM pipeline_runs")).scalar() == 1

        # Re-upgrade cleanly via preflight
        Base.metadata.create_all(bind=engine)
        ensure_g1_schema_preflight(engine)
    finally:
        get_settings.cache_clear()
        engine.dispose()


def test_postgres_real_scans_fingerprints_demo_and_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """2d: Verify real in-memory scan, fingerprints, rescan resolve, scan-all & recovery on Postgres."""
    pg_url = os.getenv("PIPELINEGUARD_TEST_POSTGRES_URL", "").strip()
    if not pg_url:
        pytest.skip("PostgreSQL service URL not configured (runs in CI postgres-integration job)")

    import app.database as db_mod
    import app.main as main_mod
    from app.services.repo_scanner import (
        reset_scan_rate_limit_for_tests,
        set_scan_transport_for_tests,
    )

    engine = create_engine(pg_url, pool_pre_ping=True)
    assert engine.dialect.name == "postgresql"
    password = secrets.token_urlsafe(24)
    origin = "https://pg-scans.example.test"
    csrf = {"Origin": origin, "X-PipelineGuard-CSRF": "1"}
    sha_v1 = hashlib.sha1(b"pg-v1").hexdigest()
    sha_v2 = hashlib.sha1(b"pg-v2").hexdigest()

    vuln_yml = (
        "name: PG Scan\non:\n  pull_request_target:\npermissions: write-all\n"
        "jobs:\n  d:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v4\n"
        '      - run: echo "${{ github.event.pull_request.title }}"\n'
    )
    clean_yml = (
        "name: Clean\non: [push]\npermissions:\n  contents: read\n"
        "jobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683\n"
        "        with:\n          persist-credentials: false\n"
    )
    use_clean_v2 = {"active": False}

    def _b64(text: str) -> dict[str, object]:
        return {"type": "file", "encoding": "base64", "size": len(text.encode()), "content": base64.b64encode(text.encode()).decode()}

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == "/repos/acme/pg-vuln":
            return httpx.Response(200, json={"default_branch": "main", "private": False})
        if p == "/repos/acme/pg-vuln/branches/main":
            return httpx.Response(200, json={"name": "main", "commit": {"sha": sha_v2 if use_clean_v2["active"] else sha_v1}})
        if p == "/repos/acme/pg-vuln/contents/.github/workflows":
            return httpx.Response(200, json=[{"type": "file", "name": "deploy.yml"}])
        if p == "/repos/acme/pg-vuln/contents/.github/workflows/deploy.yml":
            return httpx.Response(200, json=_b64(clean_yml if use_clean_v2["active"] else vuln_yml))
        return httpx.Response(404, json={"message": "Not Found"})

    reset_scan_rate_limit_for_tests()
    set_scan_transport_for_tests(httpx.MockTransport(handler))
    try:
        with engine.begin() as conn:
            for tbl in ("audit_logs", "dashboard_sessions", "security_events", "pipeline_runs", "pipelines"):
                conn.execute(text(f"DROP TABLE IF EXISTS {tbl} CASCADE"))
        Base.metadata.create_all(bind=engine)
        ensure_g1_schema_preflight(engine)

        for k, v in {
            "PIPELINEGUARD_ENV": "production",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
            "PIPELINEGUARD_SERVE_DASHBOARD": "false",
            "PIPELINEGUARD_ALLOWED_HOSTS": "pg-scans.example.test",
            "PIPELINEGUARD_ALLOWED_ORIGINS": origin,
            "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
            "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
            "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
            "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
            "DATABASE_URL": pg_url,
            "PIPELINEGUARD_DEMO_MODE": "false",
            "PIPELINEGUARD_SCAN_ON_CONNECT": "true",
            "PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS": "0",
        }.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()

        pg_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        monkeypatch.setattr(db_mod, "engine", engine)
        monkeypatch.setattr(db_mod, "SessionLocal", pg_session)
        monkeypatch.setattr(main_mod, "engine", engine)

        app = main_mod.create_app()
        with TestClient(app, base_url=origin, client=("127.0.0.1", 40000)) as client:
            assert client.post("/api/auth/login", headers=csrf, json={"username": "operator", "password": password, "browser_session": True}).status_code == 200
            r_post = client.post("/api/pipelines", headers=csrf, json={"pipeline_id": "pipe-pg-vuln", "name": "PG Vuln", "repository": "https://github.com/acme/pg-vuln", "branch": "main"})
            assert r_post.status_code == 201

            evts = client.get("/api/events", params={"pipeline_id": "pipe-pg-vuln"}).json()
            assert len(evts) >= 3
            assert all(e["fingerprint"] and e["commit_sha"] == sha_v1 and e["file_path"] == ".github/workflows/deploy.yml" for e in evts)
            runs = client.get("/api/runs", params={"pipeline_id": "pipe-pg-vuln"}).json()
            assert len(runs) == 1 and runs[0]["risk_score"] == 100

            # Rescan with fixed YAML -> auto-resolves disappeared findings in Postgres
            use_clean_v2["active"] = True
            assert client.post("/api/pipelines/scan-all", headers=csrf).status_code == 202
            evts2 = client.get("/api/events", params={"pipeline_id": "pipe-pg-vuln"}).json()
            assert all(e["status"] == "RESOLVED" for e in evts2)
            audits = client.get("/api/audit-logs", params={"pipeline_id": "pipe-pg-vuln"}).json()
            assert any("not found in scan" in (a.get("reason") or "") for a in audits)
    finally:
        set_scan_transport_for_tests(None)
        reset_scan_rate_limit_for_tests()
        get_settings.cache_clear()
        engine.dispose()
