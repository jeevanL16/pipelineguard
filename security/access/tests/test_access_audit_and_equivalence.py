"""Tests for C4/C5: access audit logging, secret non-disclosure, escalation blocks, and flag-off equivalence."""

from __future__ import annotations

import logging
import secrets
import sys
from pathlib import Path
from typing import Any

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from security.access.audit import AccessAuditLogger
from security.access.config import validate_access_policy
from security.access.jit import JitGrantService
from security.access.mfa import MfaService
from security.access.middleware import AccessControlMiddleware
from security.access.migrations.m001_jit_grants import upgrade as upgrade_jit
from security.access.migrations.m002_mfa_enrollments import upgrade as upgrade_mfa
from security.access.migrations.m003_access_audit_logs import (
    ACCESS_AUDIT_LOGS_TABLE_NAME,
)
from security.access.migrations.m003_access_audit_logs import (
    downgrade as downgrade_audit,
)
from security.access.migrations.m003_access_audit_logs import (
    upgrade as upgrade_audit,
)
from security.access.models import AccessDecision, Role
from security.access.rbac import AccessEvaluator

BACKEND_DIR = str(Path(__file__).resolve().parents[3] / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def test_access_audit_migration_roundtrip(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'acc_aud_mig.db').as_posix()}")
    try:
        assert ACCESS_AUDIT_LOGS_TABLE_NAME not in inspect(engine).get_table_names()
        upgrade_audit(engine)
        assert ACCESS_AUDIT_LOGS_TABLE_NAME in inspect(engine).get_table_names()
        downgrade_audit(engine)
        assert ACCESS_AUDIT_LOGS_TABLE_NAME not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_access_audit_records_allow_and_deny_without_leaking_tokens_or_otp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.database import Base  # type: ignore[import-not-found]
    from app.models.audit_log import AuditLog  # type: ignore[import-not-found]
    from app.models.security_event import SecurityEvent  # type: ignore[import-not-found]

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'full_access.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    upgrade_jit(engine)
    upgrade_mfa(engine)
    upgrade_audit(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    fernet_key = Fernet.generate_key().decode("utf-8")
    bearer_secret = "pgtok_" + ("s3cr3t" * 5)
    monkeypatch.setenv("PG_ACCESS_MFA_KEY", fernet_key)
    monkeypatch.setenv("PG_VIEWER_TOK", bearer_secret)

    now = 1_700_000_010
    totp_secret = pyotp.random_base32()
    otp_code = pyotp.TOTP(totp_secret).at(now)

    cfg = validate_access_policy(
        {
            "enabled": True,
            "operations": {
                "pipelines:read": {"min_role": "viewer"},
                "response:execute": {"min_role": "operator", "require_mfa": True},
                "tokens:rotate": {"min_role": "admin", "require_mfa": True},
            },
            "token_env_roles": {"PG_VIEWER_TOK": {"actor": "alice", "role": "viewer"}},
            "jit": {"enabled": True, "max_duration_seconds": 600, "allow_self_approval_non_admin": False},
            "mfa": {
                "enabled": True,
                "encryption_key_env_var": "PG_ACCESS_MFA_KEY",
                "valid_window": 1,
                "required_operations": ["response:execute", "tokens:rotate"],
            },
        }
    )

    try:
        jit = JitGrantService(cfg, SessionFactory, clock=lambda: now)
        mfa = MfaService(cfg, SessionFactory, clock=lambda: now)
        mfa.enroll_actor("alice", secret_override=totp_secret)
        auditor = AccessAuditLogger(
            session_factory=SessionFactory,
            extra_secrets=(bearer_secret, totp_secret),
            mirror_denials_to_events=True,
        )
        evaluator = AccessEvaluator(
            cfg,
            jit_lookup=jit.resolve_active_role,
            mfa_verifier=mfa.verify,
            audit_recorder=lambda d: _ignore_ret(auditor.record(d)),
        )

        caplog.set_level(logging.INFO, logger="pipelineguard.audit")
        principal = evaluator.resolve_bearer_token(bearer_secret)
        assert principal is not None and principal.base_role == Role.VIEWER

        # 1. Allowed read
        assert evaluator.authorize(principal, "pipelines:read").allowed is True
        # 2. Privilege escalation denied without JIT
        assert evaluator.authorize(principal, "response:execute", mfa_code=otp_code).allowed is False

        # 3. Grant temporary operator elevation approved by admin, verify allow with MFA, then expire
        grant = jit.request_grant(
            actor="alice",
            base_role=Role.VIEWER,
            target_role=Role.OPERATOR,
            reason="Mitigate critical CI leak",
            approved_by="sec-admin",
            duration_seconds=120,
        )
        ok_decision = evaluator.authorize(principal, "response:execute", mfa_code=otp_code)
        assert ok_decision.allowed is True
        assert ok_decision.jit_grant_id == grant.grant_id
        assert ok_decision.mfa_verified is True

        # 4. Also directly check sanitizer scrubs OTP codes from custom reason strings
        auditor.record(
            AccessDecision(
                allowed=False,
                actor="alice",
                operation="tokens:rotate",
                base_role=Role.VIEWER,
                effective_role=Role.OPERATOR,
                reason=f"Bad token={bearer_secret} otp={otp_code}",
                http_status=403,
            )
        )

        with Session(engine) as session:
            rows = session.execute(
                text(f"SELECT result, operation, actor, reason FROM {ACCESS_AUDIT_LOGS_TABLE_NAME}")  # nosec B608
            ).fetchall()
            events = session.query(SecurityEvent).all()
            audits = session.query(AuditLog).all()

        results = [r[0] for r in rows]
        assert "ALLOW" in results and "DENY" in results
        joined_reasons = " ".join(str(r[3]) for r in rows)
        assert bearer_secret not in joined_reasons
        assert otp_code not in joined_reasons
        assert totp_secret not in joined_reasons
        assert bearer_secret not in caplog.text and otp_code not in caplog.text
        assert len(events) == 2 and all(ev.source == "access-control" for ev in events)
        assert len(audits) == 2
    finally:
        engine.dispose()


def _ignore_ret(_val: str) -> None:
    return None


def test_flag_off_byte_for_byte_equivalence_against_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.auth import hash_password  # type: ignore[import-not-found]
    from app.config import get_settings  # type: ignore[import-not-found]
    from app.database import Base, get_db
    from app.main import create_app  # type: ignore[import-not-found]

    origin = "https://console.example.test"
    csrf = {"Origin": origin, "X-PipelineGuard-CSRF": "1"}
    password = secrets.token_urlsafe(24)
    scanner_token = secrets.token_urlsafe(32)
    env_vars = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": origin,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
        "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "sqlite://",
    }
    for key, val in env_vars.items():
        monkeypatch.setenv(key, val)
    get_settings.cache_clear()

    def build_client(*, with_disabled_access_mw: bool) -> tuple[TestClient, Any]:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        app = create_app()

        def override_db() -> Any:
            with Session(engine) as session:
                yield session

        app.dependency_overrides[get_db] = override_db
        if with_disabled_access_mw:
            disabled_cfg = validate_access_policy({"enabled": False})
            wrapped = AccessControlMiddleware(app, disabled_cfg, AccessEvaluator(disabled_cfg))
            return TestClient(wrapped, base_url=origin, client=("127.0.0.1", 40000)), engine
        return TestClient(app, base_url=origin, client=("127.0.0.1", 40000)), engine

    c_raw, eng_raw = build_client(with_disabled_access_mw=False)
    c_mw, eng_mw = build_client(with_disabled_access_mw=True)
    try:
        # 1. Health & unauthenticated blocks
        for method, path in [("GET", "/api/health"), ("GET", "/api/pipelines"), ("POST", "/api/events")]:
            r1 = c_raw.request(method, path)
            r2 = c_mw.request(method, path)
            assert (r1.status_code, r1.text) == (r2.status_code, r2.text)

        # 2. Operator login + pipeline + scanner ingest + status triage
        login_payload = {"username": "operator", "password": password, "browser_session": True}
        l1 = c_raw.post("/api/auth/login", headers=csrf, json=login_payload)
        l2 = c_mw.post("/api/auth/login", headers=csrf, json=login_payload)
        assert (l1.status_code, l1.json()) == (l2.status_code, l2.json())

        pipe = {"pipeline_id": "pipe-eq-1", "name": "equiv-repo"}
        p1 = c_raw.post("/api/pipelines", headers=csrf, json=pipe)
        p2 = c_mw.post("/api/pipelines", headers=csrf, json=pipe)
        assert p1.status_code == p2.status_code == 201
        assert p1.json()["pipeline_id"] == p2.json()["pipeline_id"]

        scanner_hdr = {"Authorization": f"Bearer {scanner_token}"}
        ev_body = {
            "event_id": "eq-ev-1",
            "pipeline_id": "pipe-eq-1",
            "source": "scanner",
            "event_type": "workflow_finding",
            "severity": "HIGH",
            "description": "equiv check",
        }
        e1 = c_raw.post("/api/events", headers=scanner_hdr, json=ev_body)
        e2 = c_mw.post("/api/events", headers=scanner_hdr, json=ev_body)
        assert e1.status_code == e2.status_code == 201
        assert e1.json()["event_id"] == e2.json()["event_id"]

        t1 = c_raw.patch("/api/events/eq-ev-1/status", headers=csrf, json={"status": "RESOLVED"})
        t2 = c_mw.patch("/api/events/eq-ev-1/status", headers=csrf, json={"status": "RESOLVED"})
        assert t1.status_code == t2.status_code == 200
        assert t1.json()["status"] == t2.json()["status"] == "RESOLVED"

        a1 = c_raw.get("/api/audit-logs")
        a2 = c_mw.get("/api/audit-logs")
        assert a1.status_code == a2.status_code == 200
        assert len(a1.json()) == len(a2.json()) == 1
    finally:
        c_raw.close()
        c_mw.close()
        eng_raw.dispose()
        eng_mw.dispose()
        get_settings.cache_clear()
