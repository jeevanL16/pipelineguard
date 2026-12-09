"""Tests for C3 TOTP MFA: encryption at rest, skew window, replay protection, recovery codes."""

from __future__ import annotations

from pathlib import Path

import pyotp
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from security.access.config import validate_access_policy
from security.access.mfa import MfaError, MfaService
from security.access.migrations.m002_mfa_enrollments import (
    MFA_ENROLLMENTS_TABLE_NAME,
    MFA_USED_TOKENS_TABLE_NAME,
    build_mfa_tables,
    downgrade,
    upgrade,
)
from security.access.models import AccessPrincipal, Role
from security.access.rbac import AccessEvaluator


def _mfa_policy(*, mfa_enabled: bool = True, valid_window: int = 1) -> dict[str, object]:
    return {
        "enabled": True,
        "operations": {
            "pipelines:read": {"min_role": "viewer"},
            "response:execute": {"min_role": "operator", "require_mfa": True},
            "tokens:rotate": {"min_role": "admin", "require_mfa": True},
        },
        "mfa": {
            "enabled": mfa_enabled,
            "encryption_key_env_var": "PG_TEST_MFA_KEY",
            "valid_window": valid_window,
            "issuer": "PipelineGuardTest",
            "required_operations": ["response:execute", "tokens:rotate"],
        },
    }


def test_mfa_migration_roundtrip(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'mfa_mig.db').as_posix()}")
    try:
        upgrade(engine)
        names = set(inspect(engine).get_table_names())
        assert {MFA_ENROLLMENTS_TABLE_NAME, MFA_USED_TOKENS_TABLE_NAME} <= names
        downgrade(engine)
        names_after = set(inspect(engine).get_table_names())
        assert MFA_ENROLLMENTS_TABLE_NAME not in names_after
        assert MFA_USED_TOKENS_TABLE_NAME not in names_after
    finally:
        engine.dispose()


def test_mfa_secret_encrypted_at_rest_and_missing_key_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'mfa_enc.db').as_posix()}")
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        cfg = validate_access_policy(_mfa_policy())
        monkeypatch.delenv("PG_TEST_MFA_KEY", raising=False)
        svc = MfaService(cfg, SessionFactory)
        with pytest.raises(MfaError, match="missing"):
            svc.enroll_actor("ops1")

        fernet_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("PG_TEST_MFA_KEY", fernet_key)
        raw_secret = pyotp.random_base32()
        res = svc.enroll_actor("ops1", num_recovery_codes=4, secret_override=raw_secret)
        assert len(res.recovery_codes) == 4
        assert "otpauth://totp/" in res.provisioning_uri

        # Verify DB stores neither plaintext TOTP secret nor plaintext recovery codes
        with SessionFactory() as session:
            from sqlalchemy import MetaData

            enrollments, _ = build_mfa_tables(MetaData())
            row = session.execute(select(enrollments).where(enrollments.c.actor == "ops1")).first()
            assert row is not None
            assert raw_secret not in str(row.encrypted_secret)
            for code in res.recovery_codes:
                assert code not in str(row.recovery_code_hashes)
    finally:
        engine.dispose()


def test_totp_replay_protection_clock_skew_and_recovery_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'mfa_verify.db').as_posix()}")
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setenv("PG_TEST_MFA_KEY", Fernet.generate_key().decode("utf-8"))

    now = 1_700_000_010  # aligned nicely inside 30s bucket
    raw_secret = pyotp.random_base32()
    totp = pyotp.TOTP(raw_secret)

    try:
        cfg = validate_access_policy(_mfa_policy(valid_window=1))
        svc = MfaService(cfg, SessionFactory, clock=lambda: now)
        enroll = svc.enroll_actor("ops1", num_recovery_codes=2, secret_override=raw_secret)
        evaluator = AccessEvaluator(cfg, mfa_verifier=svc.verify)
        principal = AccessPrincipal(actor="ops1", base_role=Role.OPERATOR, auth_source="rbac")

        # Non-MFA operation succeeds without MFA code
        assert evaluator.authorize(principal, "pipelines:read").allowed is True
        # MFA-protected operation denied without MFA code
        assert evaluator.authorize(principal, "response:execute").allowed is False

        # Valid code succeeds once, then immediate replay within window is rejected
        otp_now = totp.at(now)
        assert evaluator.authorize(principal, "response:execute", mfa_code=otp_now).allowed is True
        replay = evaluator.authorize(principal, "response:execute", mfa_code=otp_now)
        assert replay.allowed is False
        assert "replay" in replay.reason.lower()

        # Skew window=1 allows previous step (-30s) when clock hasn't used it, rejects -60s
        now = 1_700_000_040
        stale_code = totp.at(now - 60)
        skew_code = totp.at(now - 30)  # note step matched 1_700_000_010 was ALREADY used above!
        # Pick fresh step at +30s from future
        now = 1_700_000_130
        valid_minus_one = totp.at(now - 30)
        too_old = totp.at(now - 60)
        assert evaluator.authorize(principal, "response:execute", mfa_code=too_old).allowed is False
        assert evaluator.authorize(principal, "response:execute", mfa_code=valid_minus_one).allowed is True
        assert skew_code != "" and stale_code != ""

        # Invalid 6-digit code fails closed
        assert evaluator.authorize(principal, "response:execute", mfa_code="000000").allowed is False

        # Recovery code works once, then second attempt fails
        rec_code = enroll.recovery_codes[0]
        assert evaluator.authorize(principal, "response:execute", mfa_code=rec_code).allowed is True
        assert evaluator.authorize(principal, "response:execute", mfa_code=rec_code).allowed is False
    finally:
        engine.dispose()
