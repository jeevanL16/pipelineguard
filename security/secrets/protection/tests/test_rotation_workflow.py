"""Tests for E3/E4 secret rotation/revocation workflow, MFA hook, partial failure, audit & Slack."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from security.access.config import validate_access_policy
from security.access.mfa import MfaService
from security.access.migrations.m002_mfa_enrollments import upgrade as upgrade_mfa
from security.access.models import AccessPrincipal, Role
from security.access.rbac import AccessEvaluator
from security.secrets.protection.backends import VaultSecretsBackend
from security.secrets.protection.config import validate_secrets_config
from security.secrets.protection.migrations.m001_secret_rotation_logs import (
    ROTATION_LOGS_TABLE_NAME,
    downgrade,
    upgrade,
)
from security.secrets.protection.rotation import (
    RotationOrchestrator,
    RotationOutcome,
    RotationRequest,
)

BACKEND_DIR = str(Path(__file__).resolve().parents[4] / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def _vault_tok() -> str:
    return "hvs." + ("RotTok1234" * 2)


def test_rotation_migration_roundtrip(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'rot_mig.db').as_posix()}")
    try:
        assert ROTATION_LOGS_TABLE_NAME not in inspect(engine).get_table_names()
        upgrade(engine)
        assert ROTATION_LOGS_TABLE_NAME in inspect(engine).get_table_names()
        downgrade(engine)
        assert ROTATION_LOGS_TABLE_NAME not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_rotation_dry_run_allowlist_cooldown_idempotency_and_mfa_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.database import Base  # type: ignore[import-not-found]
    from app.models.audit_log import AuditLog  # type: ignore[import-not-found]
    from app.models.security_event import SecurityEvent  # type: ignore[import-not-found]
    from app.services import notifications  # type: ignore[import-not-found]

    vtok = _vault_tok()
    monkeypatch.setenv("PG_ROT_VTOK", vtok)
    monkeypatch.setenv("PG_ROT_MFA_KEY", Fernet.generate_key().decode("utf-8"))
    monkeypatch.setenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "https://hooks.slack.com" + "/services/T0/B0/XX")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_ENABLED", "true")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_MIN_SEVERITY", "HIGH")

    slack_msgs: list[str] = []

    def _capture_slack(payload: dict[str, Any], _cfg: Any) -> bool:
        slack_msgs.append(str(payload["text"]))
        return True

    monkeypatch.setattr(notifications, "send_slack_payload", _capture_slack)

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'rot_full.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    upgrade_mfa(engine)
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    now = 1_700_000_010
    totp_secret = pyotp.random_base32()
    otp = pyotp.TOTP(totp_secret).at(now)
    http_calls: list[tuple[str, str]] = []

    def vault_handler(request: httpx.Request) -> httpx.Response:
        http_calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"version": 2}})
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(404)

    try:
        acc_cfg = validate_access_policy(
            {
                "enabled": True,
                "operations": {"tokens:rotate": {"min_role": "admin", "require_mfa": True}},
                "mfa": {
                    "enabled": True,
                    "encryption_key_env_var": "PG_ROT_MFA_KEY",
                    "valid_window": 1,
                    "required_operations": ["tokens:rotate"],
                },
            }
        )
        mfa_svc = MfaService(acc_cfg, SessionFactory, clock=lambda: now)
        mfa_svc.enroll_actor("sec-admin", secret_override=totp_secret)
        evaluator = AccessEvaluator(acc_cfg, mfa_verifier=mfa_svc.verify)

        cfg = validate_secrets_config(
            {
                "enabled": True,
                "dry_run": False,
                "backends": {
                    "vault": {
                        "enabled": True,
                        "address": "https://vault.example.internal",
                        "token_env_var": "PG_ROT_VTOK",
                    }
                },
                "rotation": {
                    "enabled": True,
                    "dry_run": False,
                    "require_mfa": True,
                    "cooldown_seconds": 120,
                    "rate_limit_max_actions": 5,
                    "rate_limit_window_seconds": 60,
                    "allowed_secret_targets": ["ci/*"],
                },
            }
        )
        backend = VaultSecretsBackend(cfg.vault, transport=httpx.MockTransport(vault_handler))
        orch = RotationOrchestrator(
            cfg,
            backend,
            access_evaluator=evaluator,
            session_factory=SessionFactory,
            clock=lambda: float(now),
            notify_slack=True,
        )

        admin = AccessPrincipal(actor="sec-admin", base_role=Role.ADMIN, auth_source="rbac")
        req_base = RotationRequest(
            event_id="EVT-LEAK-1",
            secret_ref="ci/deploy-key",
            rule_id="github-pat",
            severity="CRITICAL",
            fingerprint="fp" * 32,
            actor="sec-admin",
            principal=admin,
            mfa_code=otp,
        )

        # 1. Dry-run override makes ZERO Vault HTTP calls
        dry_res = orch.handle_leak(req_base, dry_run_override=True)
        assert dry_res.ok is True and dry_res.outcome == RotationOutcome.DRY_RUN
        assert http_calls == []

        # 2. Disallowed target blocked by allowlist
        bad_target = RotationRequest(
            event_id="EVT-LEAK-2",
            secret_ref="prod/master-key",
            rule_id="private-key",
            severity="CRITICAL",
            fingerprint="aa" * 32,
            principal=admin,
            mfa_code=otp,
        )
        assert orch.handle_leak(bad_target).outcome == RotationOutcome.BLOCKED_ALLOWLIST
        assert http_calls == []

        # 3. Missing MFA denied by RBAC/MFA hook
        no_mfa = RotationRequest(
            event_id="EVT-LEAK-3",
            secret_ref="ci/other-key",
            rule_id="github-pat",
            severity="HIGH",
            fingerprint="bb" * 32,
            actor="sec-admin",
            principal=admin,
            mfa_code=None,
        )
        assert orch.handle_leak(no_mfa).outcome == RotationOutcome.BLOCKED_ACCESS

        # 4. Same target hits cooldown before 120s elapse; advance clock and rotate+revoke live with fresh OTP
        assert orch.handle_leak(req_base).outcome == RotationOutcome.SKIPPED_DUPLICATE
        now += 150
        otp2 = pyotp.TOTP(totp_secret).at(now)
        live_req = RotationRequest(
            event_id="EVT-LEAK-4",
            secret_ref="ci/deploy-key",
            rule_id="github-pat",
            severity="CRITICAL",
            fingerprint="cc" * 32,
            actor="sec-admin",
            principal=admin,
            mfa_code=otp2,
        )
        live_res = orch.handle_leak(live_req)
        assert live_res.ok is True and live_res.outcome == RotationOutcome.EXECUTED
        assert live_res.rotated is True and live_res.revoked is True
        assert ("POST", "/v1/secret/data/ci/deploy-key") in http_calls
        assert ("DELETE", "/v1/secret/data/ci/deploy-key") in http_calls

        with Session(engine) as session:
            assert len(session.query(SecurityEvent).all()) >= 3
            assert len(session.query(AuditLog).all()) >= 4
            rot_rows = session.execute(
                text(f"SELECT outcome, message FROM {ROTATION_LOGS_TABLE_NAME}")  # nosec B608
            ).fetchall()
        assert any(r[0] == "EXECUTED" for r in rot_rows)
        assert all(vtok not in str(r[1]) for r in rot_rows)
        assert len(slack_msgs) >= 2 and all(vtok not in m for m in slack_msgs)
    finally:
        engine.dispose()


def test_rotation_partial_failure_rotated_but_not_revoked_explicitly_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vtok = _vault_tok()
    monkeypatch.setenv("PG_PART_VTOK", vtok)

    def partial_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"version": 5}})
        if request.method == "DELETE":
            return httpx.Response(500, text=f"delete boom token={vtok}")
        return httpx.Response(404)

    cfg = validate_secrets_config(
        {
            "enabled": True,
            "dry_run": False,
            "backends": {
                "vault": {
                    "enabled": True,
                    "address": "https://vault.example.internal",
                    "token_env_var": "PG_PART_VTOK",
                    "max_retries": 0,
                }
            },
            "rotation": {
                "enabled": True,
                "dry_run": False,
                "allowed_secret_targets": ["ci/*"],
            },
        }
    )
    backend = VaultSecretsBackend(cfg.vault, transport=httpx.MockTransport(partial_handler))
    orch = RotationOrchestrator(cfg, backend, notify_slack=False)
    res = orch.handle_leak(
        RotationRequest(
            event_id="EVT-PART-1",
            secret_ref="ci/token",
            rule_id="github-pat",
            severity="CRITICAL",
            fingerprint="dd" * 32,
        )
    )
    assert res.ok is False
    assert res.outcome == RotationOutcome.PARTIAL_FAILURE
    assert res.rotated is True and res.revoked is False
    assert "partial failure" in res.message.lower()
    assert vtok not in res.message
