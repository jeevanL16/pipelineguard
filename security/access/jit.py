"""Time-boxed just-in-time role elevation service with strict expiry and approval checks."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session

from security.access.config import AccessPolicyConfig
from security.access.migrations.m001_jit_grants import JIT_GRANTS_TABLE_NAME
from security.access.models import HUMAN_ROLE_RANK, Role, utc_now_epoch


class JitGrantError(ValueError):
    """Raised when a JIT elevation grant request violates security policy."""


@dataclass(frozen=True)
class JitGrantRecord:
    """Snapshot of a time-boxed JIT role grant."""

    grant_id: str
    actor: str
    base_role: Role
    target_role: Role
    reason: str
    approved_by: str
    granted_at: int
    expires_at: int
    revoked_at: int | None = None
    revoked_by: str | None = None
    revoke_reason: str | None = None


class JitGrantService:
    """Issues, resolves, and revokes time-boxed JIT role grants in SQLAlchemy storage."""

    def __init__(
        self,
        config: AccessPolicyConfig,
        session_factory: Callable[[], Session],
        *,
        clock: Callable[[], int] | None = None,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._clock = clock or utc_now_epoch

    def _grants_table(self, session: Session) -> Table:
        bind = session.get_bind()
        if JIT_GRANTS_TABLE_NAME not in inspect(bind).get_table_names():
            raise JitGrantError(f"Table '{JIT_GRANTS_TABLE_NAME}' does not exist; run migration upgrade")
        return Table(JIT_GRANTS_TABLE_NAME, MetaData(), autoload_with=bind)

    def request_grant(
        self,
        *,
        actor: str,
        base_role: Role,
        target_role: Role,
        reason: str,
        approved_by: str,
        duration_seconds: int,
    ) -> JitGrantRecord:
        """Issue a time-boxed JIT elevation grant after enforcing policy constraints."""
        if not self._config.jit.enabled:
            raise JitGrantError("JIT elevation feature is disabled in policy")

        actor_clean = actor.strip()
        approver_clean = approved_by.strip()
        reason_clean = reason.strip()
        if not actor_clean:
            raise JitGrantError("actor must be non-empty")
        if not approver_clean:
            raise JitGrantError("approved_by must be non-empty")
        if len(reason_clean) < 5:
            raise JitGrantError("A descriptive reason (at least 5 characters) is required")

        if base_role == Role.SCANNER or target_role == Role.SCANNER:
            raise JitGrantError("Scanner role cannot receive or hold human JIT grants")
        if HUMAN_ROLE_RANK[target_role] <= HUMAN_ROLE_RANK[base_role]:
            raise JitGrantError("JIT target_role must exceed caller base_role")

        is_self_approval = actor_clean.lower() == approver_clean.lower()
        if target_role == Role.ADMIN and is_self_approval:
            raise JitGrantError("Self-approval for admin JIT elevation is strictly prohibited")
        if is_self_approval and not self._config.jit.allow_self_approval_non_admin:
            raise JitGrantError("Self-approval is disabled by JIT policy")

        if duration_seconds <= 0 or duration_seconds > self._config.jit.max_duration_seconds:
            raise JitGrantError(
                f"duration_seconds must be between 1 and {self._config.jit.max_duration_seconds}"
            )

        now = self._clock()
        expires_at = now + duration_seconds
        grant_id = f"JIT-{uuid.uuid4().hex[:20]}"

        with self._session_factory() as session:
            tbl = self._grants_table(session)
            session.execute(
                tbl.insert().values(
                    grant_id=grant_id,
                    actor=actor_clean,
                    base_role=base_role.value,
                    target_role=target_role.value,
                    reason=reason_clean,
                    approved_by=approver_clean,
                    granted_at=now,
                    expires_at=expires_at,
                )
            )
            session.commit()

        return JitGrantRecord(
            grant_id=grant_id,
            actor=actor_clean,
            base_role=base_role,
            target_role=target_role,
            reason=reason_clean,
            approved_by=approver_clean,
            granted_at=now,
            expires_at=expires_at,
        )

    def revoke_grant(self, grant_id: str, *, revoked_by: str, reason: str = "revoked") -> bool:
        """Immediately revoke an existing JIT grant."""
        if not revoked_by.strip():
            raise JitGrantError("revoked_by must be non-empty")
        now = self._clock()
        with self._session_factory() as session:
            tbl = self._grants_table(session)
            result = session.execute(
                tbl.update()
                .where(tbl.c.grant_id == grant_id, tbl.c.revoked_at.is_(None))
                .values(
                    revoked_at=now,
                    revoked_by=revoked_by.strip(),
                    revoke_reason=reason.strip() or "revoked",
                )
            )
            session.commit()
            rowcount = int(getattr(result, "rowcount", 0) or 0)
            return rowcount > 0

    def resolve_active_role(self, actor: str, base_role: Role) -> tuple[Role, str | None]:
        """Return highest non-expired, non-revoked role for actor at current clock."""
        if not self._config.jit.enabled or base_role == Role.SCANNER:
            return base_role, None

        now = self._clock()
        with self._session_factory() as session:
            tbl = self._grants_table(session)
            rows = session.execute(
                select(tbl.c.grant_id, tbl.c.target_role, tbl.c.expires_at).where(
                    tbl.c.actor == actor.strip(),
                    tbl.c.revoked_at.is_(None),
                    tbl.c.expires_at > now,
                )
            ).fetchall()

        best_role = base_role
        best_grant: str | None = None
        for grant_id, target_role_raw, _expires_at in rows:
            try:
                candidate = Role(str(target_role_raw))
            except ValueError:
                continue
            if candidate == Role.SCANNER:
                continue
            if HUMAN_ROLE_RANK[candidate] > HUMAN_ROLE_RANK[best_role]:
                best_role = candidate
                best_grant = str(grant_id)

        return best_role, best_grant
