"""Audit, event table persistence, and Slack notification bridge for incident response."""

from __future__ import annotations

import importlib
import logging
import sys
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    inspect,
    select,
)
from sqlalchemy.orm import Session

from security.response.migrations.m001_response_action_logs import (
    RESPONSE_ACTION_LOGS_TABLE_NAME,
)
from security.response.migrations.m001_response_action_logs import (
    upgrade as ensure_response_table,
)
from security.response.models import ActionOutcome, ActionResult, ResponseContext
from security.response.redact import redact_secrets

_logger = logging.getLogger("pipelineguard.response")
_audit_logger = logging.getLogger("pipelineguard.audit")

_RISK_BY_SEVERITY: dict[str, int] = {
    "CRITICAL": 95,
    "HIGH": 80,
    "MEDIUM": 60,
    "LOW": 30,
    "INFO": 10,
}

_NOTIFY_OUTCOMES = frozenset(
    {
        ActionOutcome.EXECUTED,
        ActionOutcome.FAILED,
        ActionOutcome.DRY_RUN,
        ActionOutcome.BLOCKED_ALLOWLIST,
        ActionOutcome.BLOCKED_POLICY,
    }
)


def _reflect_existing_tables(session: Session) -> tuple[Table | None, Table | None, Table | None]:
    bind = session.get_bind()
    inspector = inspect(bind)
    names = set(inspector.get_table_names())
    meta = MetaData()
    events_tbl = Table("security_events", meta, autoload_with=bind) if "security_events" in names else None
    audit_tbl = Table("audit_logs", meta, autoload_with=bind) if "audit_logs" in names else None
    if RESPONSE_ACTION_LOGS_TABLE_NAME in names:
        action_tbl: Table | None = Table(RESPONSE_ACTION_LOGS_TABLE_NAME, meta, autoload_with=bind)
    else:
        action_tbl = Table(
            RESPONSE_ACTION_LOGS_TABLE_NAME,
            meta,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("action_id", String(100), unique=True, nullable=False),
            Column("idempotency_key", String(64), nullable=False),
            Column("event_id", String(100), nullable=True),
            Column("pipeline_id", String(100), nullable=True),
            Column("repository", String(255), nullable=False),
            Column("severity", String(20), nullable=False),
            Column("action_kind", String(50), nullable=False),
            Column("provider", String(50), nullable=False),
            Column("outcome", String(30), nullable=False),
            Column("dry_run", Boolean, nullable=False),
            Column("http_status", Integer, nullable=True),
            Column("evidence_sha256", String(64), nullable=True),
            Column("evidence_path", String(500), nullable=True),
            Column("message", Text, nullable=False),
            Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        )
    return events_tbl, audit_tbl, action_tbl


def _load_slack_notifier() -> Any | None:
    """Import backend Slack notifier cleanly without requiring or altering backend modules."""
    backend_dir = str(Path(__file__).resolve().parents[2] / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    try:
        return importlib.import_module("app.services.notifications")
    except Exception:
        return None


class ResponseAuditLogger:
    """Records response actions into DB tables, Python audit logs, and Slack notifications."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] | None = None,
        extra_secrets: Iterable[str] = (),
        notify_slack: bool = True,
        actor: str = "security-response",
        auto_migrate: bool = True,
    ) -> None:
        self._session_factory = session_factory
        self._extra_secrets = tuple(s for s in extra_secrets if s)
        self._notify_slack = notify_slack
        self._actor = actor
        self._auto_migrate = auto_migrate

    def has_completed_idempotency_key(self, idempotency_key: str) -> bool:
        """Check persistent response_action_logs for a prior DRY_RUN or EXECUTED record."""
        if self._session_factory is None:
            return False
        with self._session_factory() as session:
            bind = session.get_bind()
            names = set(inspect(bind).get_table_names())
            if RESPONSE_ACTION_LOGS_TABLE_NAME not in names:
                return False
            meta = MetaData()
            tbl = Table(RESPONSE_ACTION_LOGS_TABLE_NAME, meta, autoload_with=bind)
            stmt = select(tbl.c.id).where(
                tbl.c.idempotency_key == idempotency_key,
                tbl.c.outcome.in_([ActionOutcome.EXECUTED.value, ActionOutcome.DRY_RUN.value]),
            )
            return session.execute(stmt.limit(1)).first() is not None

    def record(self, result: ActionResult, context: ResponseContext) -> str:
        """Record one planned/dry-run/executed/failed/skipped action safely."""
        safe_msg = redact_secrets(result.message, self._extra_secrets)
        safe_repo = redact_secrets(result.repository, self._extra_secrets)
        safe_event_id = redact_secrets(result.event_id, self._extra_secrets)
        safe_evidence_path = redact_secrets(result.evidence_path, self._extra_secrets) or None

        _logger.info(
            "response_action outcome=%s action=%s repo=%s event_id=%s dry_run=%s msg=%s",
            result.outcome.value,
            result.action.value,
            safe_repo,
            safe_event_id,
            result.dry_run,
            safe_msg,
        )
        _audit_logger.info(
            "incident_response_action outcome=%s action=%s event_id=%s",
            result.outcome.value,
            result.action.value,
            safe_event_id,
        )

        action_record_id = f"RESP-{result.action.value[:8].upper()}-{result.idempotency_key[:16]}"
        if self._session_factory is not None:
            self._write_database(
                action_record_id=action_record_id,
                result=result,
                context=context,
                safe_msg=safe_msg,
                safe_repo=safe_repo,
                safe_event_id=safe_event_id,
                safe_evidence_path=safe_evidence_path,
            )

        if self._notify_slack and result.outcome in _NOTIFY_OUTCOMES:
            self._send_slack_notification(
                result=result,
                context=context,
                safe_msg=safe_msg,
                safe_repo=safe_repo,
                safe_event_id=safe_event_id,
            )

        return action_record_id

    def _write_database(
        self,
        *,
        action_record_id: str,
        result: ActionResult,
        context: ResponseContext,
        safe_msg: str,
        safe_repo: str,
        safe_event_id: str,
        safe_evidence_path: str | None,
    ) -> None:
        if self._session_factory is None:
            return
        with self._session_factory() as session:
            bind = session.get_bind()
            if self._auto_migrate and RESPONSE_ACTION_LOGS_TABLE_NAME not in inspect(bind).get_table_names():
                ensure_response_table(bind)  # type: ignore[arg-type]

            events_tbl, audit_tbl, action_tbl = _reflect_existing_tables(session)
            target_event_id: str | None = None
            previous_status = "INIT"

            if events_tbl is not None:
                resp_event = session.execute(
                    select(events_tbl.c.event_id, events_tbl.c.status).where(
                        events_tbl.c.event_id == action_record_id
                    )
                ).first()
                sev_upper = context.severity.strip().upper()
                risk = _RISK_BY_SEVERITY.get(sev_upper, 50)
                desc = (
                    f"[{result.action.value}] ({result.outcome.value}) "
                    f"repo={safe_repo} trigger={safe_event_id}: {safe_msg}"
                )[:4000]

                if resp_event is None:
                    session.execute(
                        events_tbl.insert().values(
                            event_id=action_record_id,
                            pipeline_id=context.pipeline_id,
                            source="security-response",
                            event_type="incident_response",
                            severity=sev_upper,
                            risk_score=risk,
                            status=result.outcome.value,
                            description=desc,
                        )
                    )
                else:
                    previous_status = str(resp_event.status)
                    session.execute(
                        events_tbl.update()
                        .where(events_tbl.c.event_id == action_record_id)
                        .values(status=result.outcome.value, description=desc)
                    )
                target_event_id = action_record_id

            if audit_tbl is not None and target_event_id is not None:
                session.execute(
                    audit_tbl.insert().values(
                        event_id=target_event_id,
                        previous_status=previous_status[:30],
                        new_status=result.outcome.value[:30],
                        actor=self._actor[:100],
                    )
                )

            if action_tbl is not None:
                session.execute(
                    action_tbl.insert().values(
                        action_id=f"ACT-{uuid.uuid4().hex[:20]}",
                        idempotency_key=result.idempotency_key,
                        event_id=safe_event_id,
                        pipeline_id=context.pipeline_id,
                        repository=safe_repo[:255],
                        severity=context.severity.strip().upper()[:20],
                        action_kind=result.action.value[:50],
                        provider=result.provider[:50],
                        outcome=result.outcome.value[:30],
                        dry_run=result.dry_run,
                        http_status=result.http_status,
                        evidence_sha256=result.evidence_sha256,
                        evidence_path=safe_evidence_path[:500] if safe_evidence_path else None,
                        message=safe_msg,
                    )
                )
            session.commit()

    def _send_slack_notification(
        self,
        *,
        result: ActionResult,
        context: ResponseContext,
        safe_msg: str,
        safe_repo: str,
        safe_event_id: str,
    ) -> None:
        notifier = _load_slack_notifier()
        if notifier is None:
            return
        try:
            cfg = notifier.get_notification_config()
            if not cfg.is_active or not cfg.matches_severity(context.severity):
                return
            sanitize = notifier.sanitize_notification_text
            sev = sanitize(context.severity.upper(), 20)
            action_name = sanitize(result.action.value, 40)
            outcome_str = sanitize(result.outcome.value, 30)
            repo_str = sanitize(safe_repo, 80)
            ev_str = sanitize(safe_event_id, 80)
            msg_str = sanitize(safe_msg, 220)
            mode = "DRY-RUN" if result.dry_run else "LIVE"
            text = (
                f"[{cfg.project_name}] Response Action ({mode}): `{action_name}` -> `{outcome_str}`\n"
                f"• *Severity:* `{sev}`  |  *Repo:* `{repo_str}`  |  *Trigger:* `{ev_str}`\n"
                f"• *Detail:* {msg_str}"
            )
            notifier.send_slack_payload({"text": text}, cfg)
        except Exception as exc:
            _logger.warning("Response Slack notification failed: %s", type(exc).__name__)
