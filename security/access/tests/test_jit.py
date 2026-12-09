"""Tests for C2 time-boxed JIT elevation, expiry boundary, revocation, and self-approval block."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from security.access.config import validate_access_policy
from security.access.jit import JitGrantError, JitGrantService
from security.access.migrations.m001_jit_grants import (
    JIT_GRANTS_TABLE_NAME,
    downgrade,
    upgrade,
)
from security.access.models import AccessPrincipal, Role
from security.access.rbac import AccessEvaluator


def _jit_policy(*, jit_enabled: bool = True, max_duration: int = 900) -> dict[str, object]:
    return {
        "enabled": True,
        "operations": {
            "pipelines:read": {"min_role": "viewer"},
            "events:triage": {"min_role": "analyst"},
            "tokens:rotate": {"min_role": "admin"},
        },
        "jit": {
            "enabled": jit_enabled,
            "max_duration_seconds": max_duration,
            "allow_self_approval_non_admin": True,
        },
    }


def test_jit_migration_roundtrip(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'jit_mig.db').as_posix()}")
    try:
        assert JIT_GRANTS_TABLE_NAME not in inspect(engine).get_table_names()
        upgrade(engine)
        assert JIT_GRANTS_TABLE_NAME in inspect(engine).get_table_names()
        downgrade(engine)
        assert JIT_GRANTS_TABLE_NAME not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_jit_expiry_boundary_and_revocation_enforced(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'jit.db').as_posix()}")
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    now = 1_700_000_000

    try:
        cfg = validate_access_policy(_jit_policy(max_duration=600))
        svc = JitGrantService(cfg, SessionFactory, clock=lambda: now)
        evaluator = AccessEvaluator(cfg, jit_lookup=svc.resolve_active_role)
        viewer = AccessPrincipal(actor="alice", base_role=Role.VIEWER, auth_source="rbac")

        assert evaluator.authorize(viewer, "events:triage").allowed is False

        grant = svc.request_grant(
            actor="alice",
            base_role=Role.VIEWER,
            target_role=Role.ANALYST,
            reason="Incident triage coverage",
            approved_by="alice",
            duration_seconds=300,
        )
        assert grant.expires_at == now + 300

        # Active right before exact expiry boundary (expires_at - 1)
        now = grant.expires_at - 1
        decision_valid = evaluator.authorize(viewer, "events:triage")
        assert decision_valid.allowed is True
        assert decision_valid.effective_role == Role.ANALYST
        assert decision_valid.jit_grant_id == grant.grant_id

        # Denied at exact expiry boundary (now == expires_at)
        now = grant.expires_at
        decision_expired = evaluator.authorize(viewer, "events:triage")
        assert decision_expired.allowed is False
        assert decision_expired.effective_role == Role.VIEWER

        # Fresh grant revoked mid-window immediately revokes access
        now = 1_700_001_000
        second = svc.request_grant(
            actor="alice",
            base_role=Role.VIEWER,
            target_role=Role.ADMIN,
            reason="Emergency key rotation",
            approved_by="sec-lead",
            duration_seconds=300,
        )
        assert evaluator.authorize(viewer, "tokens:rotate").allowed is True
        assert svc.revoke_grant(second.grant_id, revoked_by="sec-lead", reason="done early") is True
        assert evaluator.authorize(viewer, "tokens:rotate").allowed is False
    finally:
        engine.dispose()


def test_jit_blocks_admin_self_approval_scanner_and_excessive_duration(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'jit_rules.db').as_posix()}")
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    try:
        cfg = validate_access_policy(_jit_policy(max_duration=600))
        svc = JitGrantService(cfg, SessionFactory)

        with pytest.raises(JitGrantError, match="Self-approval for admin"):
            svc.request_grant(
                actor="bob",
                base_role=Role.OPERATOR,
                target_role=Role.ADMIN,
                reason="Want admin",
                approved_by="bob",
                duration_seconds=60,
            )

        with pytest.raises(JitGrantError, match="between 1 and 600"):
            svc.request_grant(
                actor="bob",
                base_role=Role.OPERATOR,
                target_role=Role.ADMIN,
                reason="Too long duration",
                approved_by="carol",
                duration_seconds=601,
            )

        with pytest.raises(JitGrantError, match="descriptive reason"):
            svc.request_grant(
                actor="bob",
                base_role=Role.VIEWER,
                target_role=Role.ANALYST,
                reason="ok",
                approved_by="carol",
                duration_seconds=60,
            )

        with pytest.raises(JitGrantError, match="Scanner role"):
            svc.request_grant(
                actor="ci-runner",
                base_role=Role.SCANNER,
                target_role=Role.OPERATOR,
                reason="Attempt privilege escalation from scanner",
                approved_by="carol",
                duration_seconds=60,
            )
    finally:
        engine.dispose()
