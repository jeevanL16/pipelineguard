"""Audit recorder for every allow/deny access control decision (never logs secrets or TOTP codes)."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable, Iterable

from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session

from security.access.migrations.m003_access_audit_logs import (
    ACCESS_AUDIT_LOGS_TABLE_NAME,
)
from security.access.migrations.m003_access_audit_logs import (
    upgrade as ensure_access_audit_table,
)
from security.access.models import AccessDecision
from security.response.redact import redact_secrets

_access_logger = logging.getLogger("pipelineguard.access")
_backend_audit_logger = logging.getLogger("pipelineguard.audit")

_OTP_OR_RECOVERY_RE = re.compile(r"\b(\d{6}|[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4})\b")


def sanitize_access_text(value: str | None, extra_secrets: Iterable[str] = ()) -> str:
    """Scrub tokens, secrets, control characters, and 6-digit/recovery OTP codes."""
    scrubbed = redact_secrets(value, extra_secrets)
    return _OTP_OR_RECOVERY_RE.sub("[OTP_REDACTED]", scrubbed)


class AccessAuditLogger:
    """Records every ALLOW and DENY decision to logs, access_audit_logs, and backend audit tables."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] | None = None,
        extra_secrets: Iterable[str] = (),
        mirror_denials_to_events: bool = True,
        auto_migrate: bool = True,
    ) -> None:
        self._session_factory = session_factory
        self._extra_secrets = tuple(s for s in extra_secrets if s)
        self._mirror_denials_to_events = mirror_denials_to_events
        self._auto_migrate = auto_migrate

    def record(self, decision: AccessDecision) -> str:
        """Persist and log one access control evaluation (ALLOW or DENY)."""
        result_label = "ALLOW" if decision.allowed else "DENY"
        safe_actor = sanitize_access_text(decision.actor, self._extra_secrets)[:120] or "unknown"
        safe_op = sanitize_access_text(decision.operation, self._extra_secrets)[:100] or "unknown"
        safe_reason = sanitize_access_text(decision.reason, self._extra_secrets)
        base_role_val = decision.base_role.value if decision.base_role is not None else None
        eff_role_val = decision.effective_role.value if decision.effective_role is not None else None

        _access_logger.info(
            "access_decision result=%s actor=%s op=%s role=%s status=%s mfa=%s jit=%s",
            result_label,
            safe_actor,
            safe_op,
            eff_role_val or "none",
            decision.http_status,
            decision.mfa_verified,
            decision.jit_grant_id or "none",
        )
        _backend_audit_logger.info(
            "access_control result=%s actor=%s op=%s role=%s",
            result_label,
            safe_actor,
            safe_op,
            eff_role_val or "none",
        )

        audit_id = f"ACC-{uuid.uuid4().hex[:20]}"
        if self._session_factory is not None:
            self._persist(
                audit_id=audit_id,
                decision=decision,
                result_label=result_label,
                safe_actor=safe_actor,
                safe_op=safe_op,
                safe_reason=safe_reason,
                base_role_val=base_role_val,
                eff_role_val=eff_role_val,
            )
        return audit_id

    def _persist(
        self,
        *,
        audit_id: str,
        decision: AccessDecision,
        result_label: str,
        safe_actor: str,
        safe_op: str,
        safe_reason: str,
        base_role_val: str | None,
        eff_role_val: str | None,
    ) -> None:
        if self._session_factory is None:
            return
        with self._session_factory() as session:
            bind = session.get_bind()
            names = set(inspect(bind).get_table_names())
            if self._auto_migrate and ACCESS_AUDIT_LOGS_TABLE_NAME not in names:
                ensure_access_audit_table(bind)  # type: ignore[arg-type]
                names.add(ACCESS_AUDIT_LOGS_TABLE_NAME)

            meta = MetaData()
            if ACCESS_AUDIT_LOGS_TABLE_NAME in names:
                audit_access_tbl = Table(ACCESS_AUDIT_LOGS_TABLE_NAME, meta, autoload_with=bind)
                session.execute(
                    audit_access_tbl.insert().values(
                        audit_id=audit_id,
                        actor=safe_actor,
                        operation=safe_op,
                        base_role=base_role_val,
                        effective_role=eff_role_val,
                        result=result_label,
                        http_status=decision.http_status,
                        mfa_verified=decision.mfa_verified,
                        jit_grant_id=decision.jit_grant_id,
                        reason=safe_reason,
                    )
                )

            # Reuse existing backend security_events + audit_logs path on DENY events
            if (
                self._mirror_denials_to_events
                and not decision.allowed
                and "security_events" in names
                and "audit_logs" in names
            ):
                events_tbl = Table("security_events", meta, autoload_with=bind)
                audits_tbl = Table("audit_logs", meta, autoload_with=bind)
                existing_ev = session.execute(
                    select(events_tbl.c.id).where(events_tbl.c.event_id == audit_id)
                ).first()
                if existing_ev is None:
                    session.execute(
                        events_tbl.insert().values(
                            event_id=audit_id,
                            pipeline_id=None,
                            source="access-control",
                            event_type="access_denied",
                            severity="HIGH" if decision.http_status == 403 else "MEDIUM",
                            risk_score=75 if decision.http_status == 403 else 50,
                            status="DENIED",
                            description=(
                                f"Access denied for actor={safe_actor} operation={safe_op} "
                                f"role={eff_role_val or 'none'}: {safe_reason}"
                            )[:4000],
                        )
                    )
                    session.execute(
                        audits_tbl.insert().values(
                            event_id=audit_id,
                            previous_status="CHECK",
                            new_status="DENIED",
                            actor=safe_actor[:100],
                        )
                    )
            session.commit()
