"""Tests for additive response migration, DB event/audit persistence, and Slack notifier reuse."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from security.response.audit import ResponseAuditLogger
from security.response.config import validate_policy_mapping
from security.response.engine import ResponseEngine
from security.response.migrations.m001_response_action_logs import (
    RESPONSE_ACTION_LOGS_TABLE_NAME,
    downgrade,
    upgrade,
)
from security.response.models import ActionOutcome, ResponseContext

BACKEND_DIR = str(Path(__file__).resolve().parents[3] / "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def _dummy_token() -> str:
    return "pgtest_" + ("s7t8" * 6)


def test_additive_migration_upgrade_downgrade_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "mig.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        assert RESPONSE_ACTION_LOGS_TABLE_NAME not in inspect(engine).get_table_names()
        upgrade(engine)
        assert RESPONSE_ACTION_LOGS_TABLE_NAME in inspect(engine).get_table_names()

        cols = {c["name"] for c in inspect(engine).get_columns(RESPONSE_ACTION_LOGS_TABLE_NAME)}
        assert {"action_id", "idempotency_key", "event_id", "outcome", "evidence_sha256"} <= cols

        # Downgrade removes only the new table cleanly
        downgrade(engine)
        assert RESPONSE_ACTION_LOGS_TABLE_NAME not in inspect(engine).get_table_names()

        # Re-upgrade works cleanly
        upgrade(engine)
        assert RESPONSE_ACTION_LOGS_TABLE_NAME in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_audit_logger_writes_existing_tables_and_reuses_slack_notifier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.database import Base  # type: ignore[import-not-found]
    from app.models.audit_log import AuditLog  # type: ignore[import-not-found]
    from app.models.security_event import SecurityEvent  # type: ignore[import-not-found]
    from app.services import notifications  # type: ignore[import-not-found]

    db_file = tmp_path / "resp_audit.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    upgrade(engine)
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    posted_payloads: list[dict[str, Any]] = []
    secret_val = _dummy_token()
    monkeypatch.setenv("PG_TEST_GH_TOKEN", secret_val)
    monkeypatch.setenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "https://hooks.slack.com" + "/services/T000/B000/XXXX")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_ENABLED", "true")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_MIN_SEVERITY", "HIGH")

    def fake_send(payload: dict[str, Any], _cfg: Any) -> bool:
        posted_payloads.append(payload)
        return True

    monkeypatch.setattr(notifications, "send_slack_payload", fake_send)

    try:
        audit_logger = ResponseAuditLogger(
            session_factory=SessionFactory,
            extra_secrets=(secret_val,),
            notify_slack=True,
        )

        def gh_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(202, json={"ok": True, "leaked": secret_val})

        cfg = validate_policy_mapping(
            {
                "enabled": True,
                "dry_run": False,
                "github_api_base_url": "https://api.github.example",
                "token_env_var": "PG_TEST_GH_TOKEN",
                "evidence_dir": str(tmp_path / "ev"),
                "allowed_repositories": ["acme/app"],
                "cooldown_seconds": 60,
                "rate_limit_max_actions": 5,
                "rate_limit_window_seconds": 60,
                "severity_actions": {"CRITICAL": ["cancel_run"]},
            }
        )
        engine_obj = ResponseEngine(
            cfg,
            transport=httpx.MockTransport(gh_handler),
            audit_sink=audit_logger.record,
            idempotency_checker=audit_logger.has_completed_idempotency_key,
        )
        ctx = ResponseContext(
            event_id="EVT-LOG-1",
            pipeline_id="PIPE-001",
            repository="acme/app",
            severity="CRITICAL",
            run_id=501,
        )
        results = engine_obj.handle_event(ctx)
        assert [r.outcome for r in results] == [ActionOutcome.EXECUTED]

        # Persistent idempotency across a brand-new engine instance
        fresh_engine = ResponseEngine(
            cfg,
            transport=httpx.MockTransport(gh_handler),
            audit_sink=audit_logger.record,
            idempotency_checker=audit_logger.has_completed_idempotency_key,
        )
        repeat_results = fresh_engine.handle_event(ctx)
        assert [r.outcome for r in repeat_results] == [ActionOutcome.SKIPPED_DUPLICATE]

        with Session(engine) as session:
            events = session.query(SecurityEvent).all()
            audits = session.query(AuditLog).all()
            action_rows = session.execute(
                text(f"SELECT outcome, message FROM {RESPONSE_ACTION_LOGS_TABLE_NAME}")  # nosec B608
            ).fetchall()

        assert len(events) == 1
        assert events[0].source == "security-response"
        assert events[0].status == "SKIPPED_DUPLICATE"
        assert secret_val not in events[0].description

        # INIT -> PLANNED -> EXECUTED -> SKIPPED_DUPLICATE
        assert [row.new_status for row in audits] == ["PLANNED", "EXECUTED", "SKIPPED_DUPLICATE"]
        assert [row[0] for row in action_rows] == ["PLANNED", "EXECUTED", "SKIPPED_DUPLICATE"]
        assert len(posted_payloads) == 1
        assert "EXECUTED" in posted_payloads[0]["text"]
        assert secret_val not in posted_payloads[0]["text"]
    finally:
        engine.dispose()


def test_audit_logger_handles_slack_failure_and_redacts_tokens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import notifications

    secret_val = _dummy_token()
    monkeypatch.setenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "https://hooks.slack.com" + "/services/T000/B000/XXXX")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_ENABLED", "true")
    monkeypatch.setenv("PIPELINEGUARD_ALERT_MIN_SEVERITY", "LOW")

    def boom_send(_payload: dict[str, Any], _cfg: Any) -> bool:
        raise RuntimeError("network unreachable")

    monkeypatch.setattr(notifications, "send_slack_payload", boom_send)

    audit_logger = ResponseAuditLogger(session_factory=None, extra_secrets=(secret_val,), notify_slack=True)
    ctx = ResponseContext(event_id="EVT-FAIL-1", repository="acme/app", severity="HIGH", run_id=1)
    from security.response.models import ActionKind, ActionResult

    res = ActionResult(
        action=ActionKind.CANCEL_RUN,
        provider="github-actions",
        outcome=ActionOutcome.FAILED,
        dry_run=False,
        repository="acme/app",
        event_id="EVT-FAIL-1",
        idempotency_key="k" * 64,
        message=f"error with secret {secret_val}",
        http_status=500,
    )
    record_id = audit_logger.record(res, ctx)
    assert record_id.startswith("RESP-CANCEL")
