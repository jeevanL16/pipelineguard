"""Policy-driven secret rotation/revocation workflow with MFA hook, audit trail, and Slack alerts."""

from __future__ import annotations

import hashlib
import importlib
import logging
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session

from security.access.models import AccessPrincipal
from security.access.rbac import AccessEvaluator
from security.secrets.protection.backends import BackendOperationResult, SecretsBackend
from security.secrets.protection.config import SecretsProtectionConfig
from security.secrets.protection.migrations.m001_secret_rotation_logs import (
    ROTATION_LOGS_TABLE_NAME,
)
from security.secrets.protection.migrations.m001_secret_rotation_logs import (
    upgrade as ensure_rotation_table,
)
from security.secrets.protection.redact import redact_secret_text

_logger = logging.getLogger("pipelineguard.secrets.rotation")
_audit_logger = logging.getLogger("pipelineguard.audit")


class RotationOutcome(str, Enum):
    """Lifecycle outcomes for secret rotation/revocation actions."""

    PLANNED = "PLANNED"
    DRY_RUN = "DRY_RUN"
    EXECUTED = "EXECUTED"
    PARTIAL_FAILURE = "PARTIAL_FAILURE"
    FAILED = "FAILED"
    SKIPPED_DISABLED = "SKIPPED_DISABLED"
    BLOCKED_ALLOWLIST = "BLOCKED_ALLOWLIST"
    BLOCKED_ACCESS = "BLOCKED_ACCESS"
    SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"
    SKIPPED_COOLDOWN = "SKIPPED_COOLDOWN"
    SKIPPED_RATE_LIMIT = "SKIPPED_RATE_LIMIT"


@dataclass(frozen=True)
class RotationRequest:
    """Confirmed secret leak triggering rotation/revocation."""

    event_id: str
    secret_ref: str
    rule_id: str
    severity: str
    fingerprint: str
    repository: str = "pipelineguard"
    actor: str = "rotation-engine"
    action_mode: str = "rotate_and_revoke"
    mfa_code: str | None = None
    principal: AccessPrincipal | None = None


@dataclass(frozen=True)
class RotationResult:
    """Outcome summary returned and audited for every rotation workflow execution."""

    ok: bool
    outcome: RotationOutcome
    backend: str
    secret_ref: str
    event_id: str
    idempotency_key: str
    dry_run: bool
    rotated: bool
    revoked: bool
    message: str
    rotate_result: BackendOperationResult | None = None
    revoke_result: BackendOperationResult | None = None


def _load_slack_notifier() -> Any | None:
    backend_dir = str(Path(__file__).resolve().parents[3] / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    try:
        return importlib.import_module("app.services.notifications")
    except Exception:
        return None


def _target_allowed(secret_ref: str, allowlist: tuple[str, ...]) -> bool:
    if not allowlist:
        return False
    candidate = secret_ref.strip()
    for pat in allowlist:
        rule = pat.strip()
        if not rule:
            continue
        if rule.endswith("*"):
            if candidate.startswith(rule[:-1]):
                return True
        elif candidate == rule:
            return True
    return False


def _idempotency_key(req: RotationRequest) -> str:
    raw = f"{req.event_id}|{req.secret_ref}|{req.fingerprint}|{req.action_mode}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class RotationOrchestrator:
    """Coordinates allowlist, cooldown, RBAC/MFA gates, backend rotation/revocation, audit, and Slack."""

    def __init__(
        self,
        config: SecretsProtectionConfig,
        backend: SecretsBackend,
        *,
        access_evaluator: AccessEvaluator | None = None,
        session_factory: Callable[[], Session] | None = None,
        clock: Callable[[], float] | None = None,
        notify_slack: bool = True,
        auto_migrate: bool = True,
    ) -> None:
        self._config = config
        self._backend = backend
        self._access = access_evaluator
        self._session_factory = session_factory
        self._clock = clock or time.monotonic
        self._notify_slack = notify_slack
        self._auto_migrate = auto_migrate
        self._lock = threading.Lock()
        self._completed_keys: set[str] = set()
        self._cooldowns: dict[tuple[str, str], float] = {}
        self._window_timestamps: deque[float] = deque()

    def _record_audit_and_notify(
        self,
        res: RotationResult,
        req: RotationRequest,
        *,
        notify: bool,
    ) -> None:
        safe_msg = redact_secret_text(res.message)
        safe_ref = redact_secret_text(res.secret_ref)
        _logger.info(
            "secret_rotation outcome=%s backend=%s ref=%s rotated=%s revoked=%s dry_run=%s msg=%s",
            res.outcome.value,
            res.backend,
            safe_ref,
            res.rotated,
            res.revoked,
            res.dry_run,
            safe_msg,
        )
        _audit_logger.info(
            "secret_rotation_audit outcome=%s backend=%s event_id=%s ref=%s",
            res.outcome.value,
            res.backend,
            req.event_id,
            safe_ref,
        )

        if self._session_factory is not None:
            self._persist_db(res, req, safe_msg, safe_ref)

        if notify and self._notify_slack:
            self._send_slack(res, req, safe_msg, safe_ref)

    def _persist_db(
        self,
        res: RotationResult,
        req: RotationRequest,
        safe_msg: str,
        safe_ref: str,
    ) -> None:
        if self._session_factory is None:
            return
        with self._session_factory() as session:
            bind = session.get_bind()
            names = set(inspect(bind).get_table_names())
            if self._auto_migrate and ROTATION_LOGS_TABLE_NAME not in names:
                ensure_rotation_table(bind)  # type: ignore[arg-type]
                names.add(ROTATION_LOGS_TABLE_NAME)
            meta = MetaData()

            if "security_events" in names and "audit_logs" in names:
                events_tbl = Table("security_events", meta, autoload_with=bind)
                audits_tbl = Table("audit_logs", meta, autoload_with=bind)
                resp_ev_id = f"ROT-{res.idempotency_key[:16]}"
                existing = session.execute(
                    select(events_tbl.c.status).where(events_tbl.c.event_id == resp_ev_id)
                ).first()
                prev_status = str(existing.status) if existing is not None else "INIT"
                desc = (
                    f"[rotation:{res.backend}] ({res.outcome.value}) "
                    f"target={safe_ref} trigger={req.event_id}: {safe_msg}"
                )[:4000]
                if existing is None:
                    session.execute(
                        events_tbl.insert().values(
                            event_id=resp_ev_id,
                            pipeline_id=None,
                            source="secrets-rotation",
                            event_type="secret_rotation",
                            severity=req.severity.upper()[:20],
                            risk_score=90 if not res.ok else 50,
                            status=res.outcome.value[:30],
                            description=desc,
                        )
                    )
                else:
                    session.execute(
                        events_tbl.update()
                        .where(events_tbl.c.event_id == resp_ev_id)
                        .values(status=res.outcome.value[:30], description=desc)
                    )
                session.execute(
                    audits_tbl.insert().values(
                        event_id=resp_ev_id,
                        previous_status=prev_status[:30],
                        new_status=res.outcome.value[:30],
                        actor=req.actor[:100],
                    )
                )

            if ROTATION_LOGS_TABLE_NAME in names:
                rot_tbl = Table(ROTATION_LOGS_TABLE_NAME, meta, autoload_with=bind)
                session.execute(
                    rot_tbl.insert().values(
                        rotation_id=f"ROTACT-{uuid.uuid4().hex[:20]}",
                        idempotency_key=res.idempotency_key,
                        event_id=req.event_id[:100],
                        secret_ref=safe_ref[:512],
                        backend=res.backend[:50],
                        action_mode=req.action_mode[:30],
                        outcome=res.outcome.value[:30],
                        dry_run=res.dry_run,
                        rotated=res.rotated,
                        revoked=res.revoked,
                        message=safe_msg,
                    )
                )
            session.commit()

    def _send_slack(
        self,
        res: RotationResult,
        req: RotationRequest,
        safe_msg: str,
        safe_ref: str,
    ) -> None:
        notifier = _load_slack_notifier()
        if notifier is None:
            return
        try:
            cfg = notifier.get_notification_config()
            if not cfg.is_active or not cfg.matches_severity(req.severity):
                return
            san = notifier.sanitize_notification_text
            mode = "DRY-RUN" if res.dry_run else "LIVE"
            text = (
                f"[{cfg.project_name}] Secret Rotation ({mode}): `{san(res.outcome.value, 30)}` "
                f"on `{san(safe_ref, 80)}` (backend=`{san(res.backend, 40)}`)\n"
                f"• *Trigger:* `{san(req.event_id, 60)}` (`{san(req.rule_id, 40)}`)\n"
                f"• *Detail:* {san(safe_msg, 220)}"
            )
            notifier.send_slack_payload({"text": text}, cfg)
        except Exception as exc:
            _logger.warning("Rotation Slack alert failed safely: %s", type(exc).__name__)

    def handle_leak(
        self,
        req: RotationRequest,
        *,
        dry_run_override: bool | None = None,
    ) -> RotationResult:
        """Run allowlist -> cooldown -> MFA/RBAC gate -> plan -> rotate/revoke -> audit -> notify."""
        if req.action_mode not in {"rotate_and_revoke", "rotate_only", "revoke_only"}:
            raise ValueError(f"Unsupported action_mode: {req.action_mode!r}")

        key = _idempotency_key(req)
        effective_dry_run = (
            self._config.dry_run
            or self._config.rotation.dry_run
            or (bool(dry_run_override) if dry_run_override is not None else False)
        )

        if not self._config.rotation.enabled:
            res = RotationResult(
                ok=False,
                outcome=RotationOutcome.SKIPPED_DISABLED,
                backend=self._backend.backend_name,
                secret_ref=req.secret_ref,
                event_id=req.event_id,
                idempotency_key=key,
                dry_run=True,
                rotated=False,
                revoked=False,
                message="Rotation workflow is disabled (rotation.enabled=false)",
            )
            self._record_audit_and_notify(res, req, notify=False)
            return res

        if not _target_allowed(req.secret_ref, self._config.rotation.allowed_secret_targets):
            res = RotationResult(
                ok=False,
                outcome=RotationOutcome.BLOCKED_ALLOWLIST,
                backend=self._backend.backend_name,
                secret_ref=req.secret_ref,
                event_id=req.event_id,
                idempotency_key=key,
                dry_run=effective_dry_run,
                rotated=False,
                revoked=False,
                message=f"Secret target '{req.secret_ref}' is not in allowed_secret_targets",
            )
            self._record_audit_and_notify(res, req, notify=True)
            return res

        now = self._clock()
        gate_outcome: RotationOutcome | None = None
        with self._lock:
            if key in self._completed_keys:
                gate_outcome = RotationOutcome.SKIPPED_DUPLICATE
            else:
                last_ts = self._cooldowns.get((req.secret_ref, req.action_mode))
                if (
                    last_ts is not None
                    and self._config.rotation.cooldown_seconds > 0
                    and (now - last_ts) < self._config.rotation.cooldown_seconds
                ):
                    gate_outcome = RotationOutcome.SKIPPED_COOLDOWN
                else:
                    cutoff = now - self._config.rotation.rate_limit_window_seconds
                    while self._window_timestamps and self._window_timestamps[0] <= cutoff:
                        self._window_timestamps.popleft()
                    if len(self._window_timestamps) >= self._config.rotation.rate_limit_max_actions:
                        gate_outcome = RotationOutcome.SKIPPED_RATE_LIMIT

        if gate_outcome is not None:
            res = RotationResult(
                ok=False,
                outcome=gate_outcome,
                backend=self._backend.backend_name,
                secret_ref=req.secret_ref,
                event_id=req.event_id,
                idempotency_key=key,
                dry_run=effective_dry_run,
                rotated=False,
                revoked=False,
                message=f"Rotation action skipped due to {gate_outcome.value}",
            )
            self._record_audit_and_notify(res, req, notify=False)
            return res

        if self._access is not None:
            decision = self._access.authorize(req.principal, "tokens:rotate", mfa_code=req.mfa_code)
            if not decision.allowed:
                res = RotationResult(
                    ok=False,
                    outcome=RotationOutcome.BLOCKED_ACCESS,
                    backend=self._backend.backend_name,
                    secret_ref=req.secret_ref,
                    event_id=req.event_id,
                    idempotency_key=key,
                    dry_run=effective_dry_run,
                    rotated=False,
                    revoked=False,
                    message=f"Access/MFA gate denied: {decision.reason}",
                )
                self._record_audit_and_notify(res, req, notify=True)
                return res
        elif self._config.rotation.require_mfa:
            res = RotationResult(
                ok=False,
                outcome=RotationOutcome.BLOCKED_ACCESS,
                backend=self._backend.backend_name,
                secret_ref=req.secret_ref,
                event_id=req.event_id,
                idempotency_key=key,
                dry_run=effective_dry_run,
                rotated=False,
                revoked=False,
                message="MFA gate required by rotation policy but no AccessEvaluator configured",
            )
            self._record_audit_and_notify(res, req, notify=True)
            return res

        planned = RotationResult(
            ok=True,
            outcome=RotationOutcome.PLANNED,
            backend=self._backend.backend_name,
            secret_ref=req.secret_ref,
            event_id=req.event_id,
            idempotency_key=key,
            dry_run=effective_dry_run,
            rotated=False,
            revoked=False,
            message=f"Planned {req.action_mode} on {req.secret_ref} (dry_run={effective_dry_run})",
        )
        self._record_audit_and_notify(planned, req, notify=False)

        rot_res: BackendOperationResult | None = None
        rev_res: BackendOperationResult | None = None
        do_rotate = req.action_mode in {"rotate_and_revoke", "rotate_only"}
        do_revoke = req.action_mode in {"rotate_and_revoke", "revoke_only"}

        if do_rotate:
            try:
                rot_res = self._backend.rotate(req.secret_ref, dry_run=effective_dry_run)
            except Exception as exc:
                rot_res = BackendOperationResult(
                    ok=False,
                    backend=self._backend.backend_name,
                    operation="rotate",
                    secret_ref=req.secret_ref,
                    dry_run=effective_dry_run,
                    message=redact_secret_text(f"Rotate raised {type(exc).__name__}: {exc}"),
                )

        if do_revoke:
            try:
                rev_res = self._backend.revoke(req.secret_ref, dry_run=effective_dry_run)
            except Exception as exc:
                rev_res = BackendOperationResult(
                    ok=False,
                    backend=self._backend.backend_name,
                    operation="revoke",
                    secret_ref=req.secret_ref,
                    dry_run=effective_dry_run,
                    message=redact_secret_text(f"Revoke raised {type(exc).__name__}: {exc}"),
                )

        rotated_ok = bool(rot_res.ok) if do_rotate and rot_res is not None else False
        revoked_ok = bool(rev_res.ok) if do_revoke and rev_res is not None else False

        all_succeeded = (not do_rotate or rotated_ok) and (not do_revoke or revoked_ok)
        if all_succeeded:
            outcome = RotationOutcome.DRY_RUN if effective_dry_run else RotationOutcome.EXECUTED
            ok_flag = True
            msg = f"Completed {req.action_mode} cleanly (dry_run={effective_dry_run})"
        elif do_rotate and do_revoke and rotated_ok and not revoked_ok:
            outcome = RotationOutcome.PARTIAL_FAILURE
            ok_flag = False
            rev_err = rev_res.message if rev_res is not None else "unknown revoke error"
            msg = f"Partial failure: secret rotated cleanly, but revoke failed: {rev_err}"
        else:
            outcome = RotationOutcome.FAILED
            ok_flag = False
            parts = [r.message for r in (rot_res, rev_res) if r is not None and not r.ok]
            msg = f"Rotation workflow failed: {'; '.join(parts)}"

        final_res = RotationResult(
            ok=ok_flag,
            outcome=outcome,
            backend=self._backend.backend_name,
            secret_ref=req.secret_ref,
            event_id=req.event_id,
            idempotency_key=key,
            dry_run=effective_dry_run,
            rotated=rotated_ok,
            revoked=revoked_ok,
            message=redact_secret_text(msg),
            rotate_result=rot_res,
            revoke_result=rev_res,
        )
        if ok_flag:
            with self._lock:
                self._completed_keys.add(key)
                self._cooldowns[(req.secret_ref, req.action_mode)] = now
                self._window_timestamps.append(now)

        self._record_audit_and_notify(final_res, req, notify=True)
        return final_res
