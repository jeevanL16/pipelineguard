"""Typed models for RBAC, JIT elevation, MFA verification, and access audit records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Role(str, Enum):
    """PipelineGuard access control roles."""

    VIEWER = "viewer"
    ANALYST = "analyst"
    OPERATOR = "operator"
    ADMIN = "admin"
    SCANNER = "scanner"


HUMAN_ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 10,
    Role.ANALYST: 20,
    Role.OPERATOR: 30,
    Role.ADMIN: 40,
}


def utc_now_epoch() -> int:
    """Return the current UNIX timestamp as whole seconds."""
    return int(datetime.now(timezone.utc).timestamp())


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def role_satisfies(held: Role, minimum: Role) -> bool:
    """Return True if held role satisfies the minimum human role requirement.

    Role.SCANNER is strictly ingest-only and never satisfies human role levels.
    """
    if held == Role.SCANNER or minimum == Role.SCANNER:
        return held == minimum
    return HUMAN_ROLE_RANK[held] >= HUMAN_ROLE_RANK[minimum]


@dataclass(frozen=True)
class OperationPolicy:
    """Policy requirement for a single named operation."""

    operation: str
    min_role: Role | None = None
    allowed_roles: frozenset[Role] = field(default_factory=frozenset)
    require_mfa: bool = False

    def permits(self, role: Role) -> bool:
        """Check whether a role is authorized for this operation."""
        if self.allowed_roles:
            return role in self.allowed_roles
        if self.min_role is not None:
            return role_satisfies(role, self.min_role)
        return False


@dataclass(frozen=True)
class AccessPrincipal:
    """Resolved authenticated caller identity prior to JIT/MFA elevation."""

    actor: str
    base_role: Role
    auth_source: str


@dataclass(frozen=True)
class AccessDecision:
    """Authorization decision produced for one access evaluation."""

    allowed: bool
    actor: str
    operation: str
    base_role: Role | None
    effective_role: Role | None
    reason: str
    mfa_verified: bool = False
    jit_grant_id: str | None = None
    http_status: int = 200
    timestamp_utc: str = field(default_factory=utc_now_iso)
