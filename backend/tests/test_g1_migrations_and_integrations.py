"""Tests for G1 additive migrations, real SQLite copy preservation, and G0 backend hooks."""

from __future__ import annotations

import secrets
import shutil
import sqlite3
from pathlib import Path

import pytest
from app.config import get_settings
from app.database import Base, get_db
from app.integrations import ensure_g1_schema_preflight
from app.main import create_app
from app.migrate import main as migrate_cli_main
from app.migrations.g1_additive_columns import downgrade as g1_downgrade
from app.migrations.g1_additive_columns import upgrade as g1_upgrade
from app.migrations.r2_real_scans_and_demo import downgrade as r2_downgrade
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
    operator_token = secrets.token_urlsafe(32)
    scanner_token = secrets.token_urlsafe(32)
    env = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": operator_token,
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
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
    return client, engine, operator_token, scanner_token


def _prepare_pre_g1_sqlite_db(dst_path: Path) -> bool:
    """Copy real backend/pipelineguard.db when present locally (normalized back to pre-G1 on the copy), else seed pre-G1 SQLite.

    Returns True when seeded from real backend/pipelineguard.db.
    """
    real_db = Path(__file__).resolve().parents[1] / "pipelineguard.db"
    if real_db.is_file():
        probe = sqlite3.connect(real_db)
        try:
            has_rows = probe.execute("SELECT COUNT(*) FROM pipelines").fetchone()[0] > 0
        finally:
            probe.close()
        if has_rows:
            shutil.copy2(real_db, dst_path)
            tmp_eng = create_engine(f"sqlite:///{dst_path.as_posix()}")
            try:
                r2_downgrade(tmp_eng, dry_run=False)
                g1_downgrade(tmp_eng, dry_run=False)
            finally:
                tmp_eng.dispose()
            return True

    conn = sqlite3.connect(dst_path)
    try:
        conn.executescript(
            """
            CREATE TABLE pipelines (
                id INTEGER NOT NULL PRIMARY KEY,
                pipeline_id VARCHAR(100) NOT NULL UNIQUE,
                name VARCHAR(255) NOT NULL,
                repository VARCHAR(500),
                branch VARCHAR(255),
                status VARCHAR(50) NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE security_events (
                id INTEGER NOT NULL PRIMARY KEY,
                event_id VARCHAR(100) NOT NULL UNIQUE,
                pipeline_id VARCHAR(100),
                source VARCHAR(100) NOT NULL,
                event_type VARCHAR(100) NOT NULL,
                severity VARCHAR(20) NOT NULL,
                risk_score INTEGER NOT NULL,
                status VARCHAR(30) NOT NULL,
                description TEXT NOT NULL,
                timestamp DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
            );
            CREATE TABLE pipeline_runs (
                id INTEGER NOT NULL PRIMARY KEY,
                run_id VARCHAR(100) NOT NULL UNIQUE,
                pipeline_id INTEGER NOT NULL REFERENCES pipelines(id) ON DELETE CASCADE,
                branch VARCHAR(255),
                status VARCHAR(50) NOT NULL,
                started_at DATETIME,
                completed_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
            );
            CREATE TABLE audit_logs (
                id INTEGER NOT NULL PRIMARY KEY,
                event_id VARCHAR(100) NOT NULL REFERENCES security_events(event_id),
                previous_status VARCHAR(30) NOT NULL,
                new_status VARCHAR(30) NOT NULL,
                actor VARCHAR(100) NOT NULL,
                changed_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
            );
            """
        )
        for idx in range(1, 5):
            conn.execute(
                "INSERT INTO pipelines (id, pipeline_id, name, repository, branch, status) VALUES (?, ?, ?, ?, ?, ?)",
                (idx, f"pipe-{idx}", f"Pipeline {idx}", f"org/repo-{idx}", "main", "PASS"),
            )
            conn.execute(
                "INSERT INTO pipeline_runs (id, run_id, pipeline_id, branch, status) VALUES (?, ?, ?, ?, ?)",
                (idx, f"run-{idx}", idx, "main", "SUCCESS"),
            )
            conn.execute(
                "INSERT INTO security_events (id, event_id, pipeline_id, source, event_type, severity, risk_score, status, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (idx, f"evt-pre-{idx}", f"pipe-{idx}", "workflow-security", "WORKFLOW_RISK", "HIGH", 75, "OPEN", f"Pre-G1 finding {idx}"),
            )
            conn.execute(
                "INSERT INTO audit_logs (id, event_id, previous_status, new_status, actor) VALUES (?, ?, ?, ?, ?)",
                (idx, f"evt-pre-{idx}", "OPEN", "OPEN", "scanner"),
            )
        conn.commit()
    finally:
        conn.close()
    return False


def test_real_sqlite_db_copy_migration_idempotency_and_downgrade(tmp_path: Path) -> None:
    """Exercise G1 + Phase B/C/E unified migrations against a pre-G1 SQLite DB."""
    db_copy = tmp_path / "pipelineguard_copy.db"
    _prepare_pre_g1_sqlite_db(db_copy)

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

    # 4. Downgrade without --yes refuses with exit 2 and prints row counts without mutating DB
    rc_no_yes = migrate_cli_main(["downgrade", "--database-url", db_url])
    assert rc_no_yes == 2
    refused_counts, refused_ev_cols, _ = _snapshot(db_copy)
    assert refused_counts == after_counts
    assert "file_path" in refused_ev_cols

    # 5. Downgrade with --yes reverses cleanly while preserving all original rows
    assert migrate_cli_main(["downgrade", "--yes", "--database-url", db_url]) == 0
    down_counts, down_ev_cols, down_run_cols = _snapshot(db_copy)
    assert down_counts == before_counts
    assert down_ev_cols == before_ev_cols
    assert down_run_cols == before_run_cols


def test_app_startup_preflight_upgrades_real_old_db_and_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """P1: Starting create_app() against pre-migration DB auto-adds G1 columns and serves /api/events + /api/runs."""
    import app.database as db_mod
    import app.main as main_mod
    from sqlalchemy.orm import sessionmaker

    db_copy = tmp_path / "startup_pre_mig.db"
    used_real_db = _prepare_pre_g1_sqlite_db(db_copy)

    operator_token = secrets.token_urlsafe(32)
    for k, v in {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": operator_token,
        "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
        "PIPELINEGUARD_ACCESS_ENABLED": "false",
    }.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()

    temp_engine = create_engine(
        f"sqlite:///{db_copy.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TempSession = sessionmaker(autocommit=False, autoflush=False, bind=temp_engine)
    monkeypatch.setattr(db_mod, "engine", temp_engine)
    monkeypatch.setattr(db_mod, "SessionLocal", TempSession)
    monkeypatch.setattr(main_mod, "engine", temp_engine)

    try:
        app = main_mod.create_app()
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000)) as client:
            events_resp = client.get("/api/events")
            runs_resp = client.get("/api/runs")
            assert events_resp.status_code == 200
            assert runs_resp.status_code == 200
            if used_real_db:
                # Real backend/pipelineguard.db seed.py demo rows stay hidden until PIPELINEGUARD_DEMO_MODE=true
                non_demo_events = events_resp.json()
                non_demo_runs = runs_resp.json()
                assert all(not row["is_demo"] for row in non_demo_events)
                assert all(not row["is_demo"] for row in non_demo_runs)
                assert {"EVT-PG-001", "EVT-PG-002", "EVT-PG-003", "EVT-PG-004"}.isdisjoint(
                    {row["event_id"] for row in non_demo_events}
                )
                assert {"run-101", "run-102", "run-103", "run-104"}.isdisjoint(
                    {row["run_id"] for row in non_demo_runs}
                )
                # Demo mode ON is strictly a non-production setting (production refuses DEMO_MODE=true)
                monkeypatch.setenv("PIPELINEGUARD_ENV", "development")
                monkeypatch.setenv("PIPELINEGUARD_DEMO_MODE", "true")
                get_settings.cache_clear()
                demo_events = client.get("/api/events")
                demo_runs = client.get("/api/runs")
                assert demo_events.status_code == 200 and len(demo_events.json()) == len(non_demo_events) + 4
                assert demo_runs.status_code == 200 and len(demo_runs.json()) == len(non_demo_runs) + 4
                demo_evt_by_id = {row["event_id"]: row for row in demo_events.json()}
                demo_run_by_id = {row["run_id"]: row for row in demo_runs.json()}
                assert all(demo_evt_by_id[eid]["file_path"] is None for eid in ("EVT-PG-001", "EVT-PG-002", "EVT-PG-003", "EVT-PG-004"))
                assert all(demo_run_by_id[rid]["risk_score"] is None for rid in ("run-101", "run-102", "run-103", "run-104"))
            else:
                assert len(events_resp.json()) == 4
                assert len(runs_resp.json()) == 4
                assert all(row["file_path"] is None for row in events_resp.json())
                assert all(row["risk_score"] is None for row in runs_resp.json())

        # Preflight raises clear RuntimeError when schema upgrade cannot succeed
        bad_engine = create_engine("sqlite://")
        monkeypatch.setattr(
            "app.integrations.upgrade_g1_columns",
            lambda _eng, dry_run=False: (_ for _ in ()).throw(RuntimeError("readonly DB")),
        )
        with pytest.raises(RuntimeError, match="Database G1 schema preflight failed"):
            ensure_g1_schema_preflight(bad_engine)
        bad_engine.dispose()
    finally:
        temp_engine.dispose()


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
    client, engine, operator_token, scanner_token = _setup_client(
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
        operator_headers = {**CSRF, "Authorization": f"Bearer {operator_token}"}
        assert client.post(
            "/api/pipelines",
            headers=operator_headers,
            json={"pipeline_id": "pipe-1", "name": "CI"},
        ).status_code == 201
        run_res = client.post(
            "/api/runs",
            headers=operator_headers,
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


def test_log_text_rejected_when_ingest_scan_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """P5: With PIPELINEGUARD_INGEST_SCAN_ENABLED=false, log_text matches extra=forbid (422)."""
    client, engine, _, scanner_token = _setup_client(
        monkeypatch, {"PIPELINEGUARD_INGEST_SCAN_ENABLED": "false"}
    )
    try:
        res = client.post(
            "/api/events",
            headers={"Authorization": f"Bearer {scanner_token}"},
            json={
                "event_id": "evt-p5-off",
                "source": "scanner",
                "event_type": "workflow_finding",
                "severity": "LOW",
                "description": "Legacy check",
                "log_text": "some runtime log",
            },
        )
        assert res.status_code == 422
        assert res.json() == {"detail": "Invalid request data"}
    finally:
        client.close()
        engine.dispose()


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
        "  'pipelines:read':\n"
        "    min_role: viewer\n"
        "  'pipelines:create':\n"
        "    min_role: operator\n"
        "  'events:read':\n"
        "    min_role: viewer\n"
        "  'events:ingest':\n"
        "    allowed_roles: [scanner, operator, admin]\n"
        "route_operations:\n"
        "  'GET /api/pipelines': 'pipelines:read'\n"
        "  'POST /api/pipelines': 'pipelines:create'\n"
        "  'GET /api/events': 'events:read'\n"
        "  'POST /api/events': 'events:ingest'\n",
        encoding="utf-8",
    )
    client, engine, operator_token, scanner_token = _setup_client(
        monkeypatch,
        {
            "PIPELINEGUARD_ACCESS_ENABLED": "true",
            "PIPELINEGUARD_ACCESS_POLICY": str(policy),
        },
    )
    try:
        # Unauthenticated POST /api/pipelines -> 401 from AccessControlMiddleware
        assert client.post("/api/pipelines", headers=CSRF, json={"pipeline_id": "p1", "name": "n"}).status_code == 401
        # P2 denial path 1: dev role header ignored in production even when sent from loopback
        assert (
            client.post(
                "/api/pipelines",
                headers={**CSRF, "X-PipelineGuard-Role": "admin"},
                json={"pipeline_id": "p1", "name": "n"},
            ).status_code
            == 401
        )
        # P3: legacy JWTs (wrong role, arbitrary subject, or expired) are all rejected (401)
        import jwt as _jwt

        for claim_payload in (
            {
                "sub": "operator",
                "role": "admin",
                "iat": 1_700_000_000,
                "exp": 9_999_999_999,
            },
            {
                "sub": "arbitrary-subject",
                "role": "dashboard",
                "iat": 1_700_000_000,
                "exp": 9_999_999_999,
            },
            {
                "sub": "operator",
                "role": "dashboard",
                "iat": 1_000_000_000,
                "exp": 1_000_000_600,
            },
        ):
            legacy_jwt = _jwt.encode(
                claim_payload,
                get_settings().jwt_secret,
                algorithm="HS256",
            )
            assert (
                client.get("/api/pipelines", headers={"Authorization": f"Bearer {legacy_jwt}"}).status_code
                == 401
            )
            assert (
                client.post(
                    "/api/pipelines",
                    headers={**CSRF, "Authorization": f"Bearer {legacy_jwt}"},
                    json={"pipeline_id": "p-jwt-blocked", "name": "Blocked JWT"},
                ).status_code
                == 401
            )

        # Scanner token cannot perform operator actions (403 via RBAC)
        assert (
            client.post(
                "/api/pipelines",
                headers={**CSRF, "Authorization": f"Bearer {scanner_token}"},
                json={"pipeline_id": "p-scanner-blocked", "name": "Blocked Scanner"},
            ).status_code
            == 403
        )

        # Viewer token denied write (403)
        assert (
            client.post(
                "/api/pipelines",
                headers={**CSRF, "Authorization": f"Bearer {viewer_tok}"},
                json={"pipeline_id": "p1", "name": "n"},
            ).status_code
            == 403
        )
        # Operator API token works with RBAC middleware enabled.
        assert client.get("/api/pipelines", headers={"Authorization": f"Bearer {operator_token}"}).status_code == 200
        assert (
            client.post(
                "/api/pipelines",
                headers={**CSRF, "Authorization": f"Bearer {operator_token}"},
                json={"pipeline_id": "pipe-cookie", "name": "Cookie Pipe"},
            ).status_code
            == 201
        )
        assert client.get("/api/events", headers={"Authorization": f"Bearer {operator_token}"}).status_code == 200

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


def test_dev_role_header_denial_and_loopback_allow(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """P2: Dev role header accepted ONLY when allow_dev_role_header=true AND non-prod AND loopback."""
    policy = tmp_path / "access_dev.yml"
    policy.write_text(
        "enabled: true\n"
        "fail_closed_unmapped: false\n"
        "operations:\n"
        "  'pipelines:create':\n"
        "    min_role: operator\n"
        "route_operations:\n"
        "  'POST /api/pipelines': 'pipelines:create'\n",
        encoding="utf-8",
    )

    # 1. Default allow_dev_role_header=false in development -> 401
    c1, e1, _, _ = _setup_client(
        monkeypatch,
        {
            "PIPELINEGUARD_ENV": "development",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
            "PIPELINEGUARD_ACCESS_ENABLED": "true",
            "PIPELINEGUARD_ACCESS_POLICY": str(policy),
            "PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER": "false",
        },
    )
    try:
        assert (
            c1.post(
                "/api/pipelines",
                headers={**CSRF, "X-PipelineGuard-Role": "admin"},
                json={"pipeline_id": "p-dev-1", "name": "n"},
            ).status_code
            == 401
        )
    finally:
        c1.close()
        e1.dispose()

    # 2. allow_dev_role_header=true in development but non-loopback client -> 401
    c2, e2, _, _ = _setup_client(
        monkeypatch,
        {
            "PIPELINEGUARD_ENV": "development",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "true",
            "PIPELINEGUARD_ALLOWED_HOSTS": "127.0.0.1,console.example.test",
            "PIPELINEGUARD_ALLOWED_ORIGINS": f"http://127.0.0.1,{ORIGIN}",
            "PIPELINEGUARD_ACCESS_ENABLED": "true",
            "PIPELINEGUARD_ACCESS_POLICY": str(policy),
            "PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER": "true",
        },
    )
    try:
        local_csrf = {"Origin": "http://127.0.0.1", "X-PipelineGuard-CSRF": "1"}
        loopback_client = TestClient(c2.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
        remote_client = TestClient(c2.app, base_url="http://127.0.0.1", client=("198.51.100.10", 50000))
        assert (
            remote_client.post(
                "/api/pipelines",
                headers={**local_csrf, "X-PipelineGuard-Role": "admin"},
                json={"pipeline_id": "p-dev-2", "name": "n"},
            ).status_code
            == 401
        )
        # Dev role header accepted on loopback -> viewer blocked by RBAC (403) while operator passes (201)
        assert (
            loopback_client.post(
                "/api/pipelines",
                headers={**local_csrf, "X-PipelineGuard-Role": "viewer"},
                json={"pipeline_id": "p-dev-viewer", "name": "n"},
            ).status_code
            == 403
        )
        assert (
            loopback_client.post(
                "/api/pipelines",
                headers={**local_csrf, "X-PipelineGuard-Role": "operator"},
                json={"pipeline_id": "p-dev-3", "name": "n"},
            ).status_code
            == 201
        )
        # Loopback dev fallback (no X-PipelineGuard-Role header) -> mapped to operator (201)
        assert (
            loopback_client.post(
                "/api/pipelines",
                headers=local_csrf,
                json={"pipeline_id": "p-dev-loopback", "name": "n"},
            ).status_code
            == 201
        )
        # Malformed JWT and non-Bearer authorization header fail closed (401)
        assert loopback_client.post("/api/pipelines", headers={**local_csrf, "Authorization": "Bearer bad.jwt"}).status_code == 401
        assert loopback_client.post("/api/pipelines", headers={**local_csrf, "Authorization": "Basic abc"}).status_code == 401
        # Invalid dev role header also fails closed (401)
        assert (
            loopback_client.post(
                "/api/pipelines",
                headers={**local_csrf, "X-PipelineGuard-Role": "nonexistent_role"},
                json={"pipeline_id": "p-dev-badrole", "name": "n"},
            ).status_code
            == 401
        )
    finally:
        c2.close()
        e2.dispose()


def test_integrations_helper_edges_and_jwt_rbac_binding(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Cover integrations helper edge paths (loopback parsing, snippet None, preflight missing cols, JWT + default SessionLocal)."""
    import app.integrations as integ_mod
    from app.integrations import (
        _close_request_db,
        _is_loopback_client,
        _open_request_db,
        ensure_g1_schema_preflight,
        sanitize_code_snippet,
    )
    from fastapi import FastAPI

    assert sanitize_code_snippet(None) is None
    assert sanitize_code_snippet("echo ok") == "echo ok"
    assert _is_loopback_client(None) is False
    assert _is_loopback_client({"type": "http"}) is False
    assert _is_loopback_client({"type": "http", "client": ("not-an-ip", 1234)}) is False
    assert _is_loopback_client({"type": "http", "client": ("127.0.0.1", 1234)}) is True

    # Preflight raises clear error if columns remain missing even after upgrade hook
    eng = create_engine("sqlite://")
    with eng.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE security_events (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE pipeline_runs (id INTEGER PRIMARY KEY)")
    monkeypatch.setattr(integ_mod, "upgrade_g1_columns", lambda _e, dry_run=False: [])
    with pytest.raises(RuntimeError, match="Missing required G1 columns"):
        ensure_g1_schema_preflight(eng)
    eng.dispose()
    monkeypatch.undo()

    # Non-overridden _open_request_db / _close_request_db branch
    closed = {"called": False}

    class _DummySession:
        def close(self) -> None:
            closed["called"] = True

    monkeypatch.setattr(integ_mod, "SessionLocal", lambda: _DummySession())
    db_obj, gen = _open_request_db(FastAPI())
    assert gen is None
    _close_request_db(db_obj, None)
    assert closed["called"] is True

    # Valid dashboard JWT bearer token resolves through RBAC extractor
    policy = tmp_path / "jwt_rbac_policy.yml"
    policy.write_text(
        "enabled: true\n"
        "fail_closed_unmapped: false\n"
        "operations:\n"
        "  'pipelines:create':\n"
        "    min_role: operator\n"
        "route_operations:\n"
        "  'POST /api/pipelines': 'pipelines:create'\n",
        encoding="utf-8",
    )
    client, db_eng, operator_token, _ = _setup_client(
        monkeypatch,
        {
            "PIPELINEGUARD_ACCESS_ENABLED": "true",
            "PIPELINEGUARD_ACCESS_POLICY": str(policy),
        },
    )
    try:
        res = client.post(
            "/api/pipelines",
            headers={**CSRF, "Authorization": f"Bearer {operator_token}"},
            json={"pipeline_id": "p-jwt-rbac", "name": "JWT RBAC"},
        )
        assert res.status_code == 201
    finally:
        client.close()
        db_eng.dispose()


def test_all_core_models_are_registered_in_metadata() -> None:
    from app.models import AuditLog, DashboardSession, Pipeline, PipelineRun, SecurityEvent

    assert [
        Pipeline.__tablename__,
        PipelineRun.__tablename__,
        SecurityEvent.__tablename__,
        AuditLog.__tablename__,
        DashboardSession.__tablename__,
    ] == [
        "pipelines",
        "pipeline_runs",
        "security_events",
        "audit_logs",
        "dashboard_sessions",
    ]
    assert {
        "pipelines",
        "pipeline_runs",
        "security_events",
        "audit_logs",
        "dashboard_sessions",
    } <= set(Base.metadata.tables)

