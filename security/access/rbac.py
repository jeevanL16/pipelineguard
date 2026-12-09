"""RBAC evaluator, timing-safe credential resolver, and route matcher."""

from __future__ import annotations

import os
import secrets
from collections.abc import Callable

from security.access.config import AccessPolicyConfig
from security.access.models import HUMAN_ROLE_RANK, AccessDecision, AccessPrincipal, Role

JitRoleLookup = Callable[[str, Role], tuple[Role, str | None]]
MfaVerifier = Callable[[str, str | None], tuple[bool, str]]
AuditRecorder = Callable[[AccessDecision], None]


def timing_safe_equal(presented: str, expected: str) -> bool:
    """Constant-time token comparison resilient to differing token lengths."""
    if not presented or not expected:
        return False
    return secrets.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))


def match_route_pattern(pattern: str, method: str, path: str) -> bool:
    """Match 'METHOD /path/*' patterns safely without regex backtracking."""
    pat_method, pat_path = pattern.split(" ", 1)
    if pat_method.upper() != method.upper():
        return False
    pat_parts = [p for p in pat_path.strip("/").split("/") if p]
    req_parts = [p for p in path.strip("/").split("/") if p]
    if len(pat_parts) != len(req_parts):
        return False
    return all(pat_seg == "*" or pat_seg == req_seg for pat_seg, req_seg in zip(pat_parts, req_parts, strict=True))


class AccessEvaluator:
    """Evaluates RBAC, optional JIT elevation, optional MFA, and emits audit decisions."""

    def __init__(
        self,
        config: AccessPolicyConfig,
        *,
        jit_lookup: JitRoleLookup | None = None,
        mfa_verifier: MfaVerifier | None = None,
        audit_recorder: AuditRecorder | None = None,
    ) -> None:
        self._config = config
        self._jit_lookup = jit_lookup
        self._mfa_verifier = mfa_verifier
        self._audit_recorder = audit_recorder

    def resolve_bearer_token(self, presented_token: str) -> AccessPrincipal | None:
        """Resolve an environment-configured service/role token via timing-safe comparison."""
        cleaned = presented_token.strip()
        if not cleaned:
            return None
        for binding in self._config.token_bindings:
            expected = os.getenv(binding.env_var, "").strip()
            if expected and timing_safe_equal(cleaned, expected):
                return AccessPrincipal(
                    actor=binding.actor,
                    base_role=binding.role,
                    auth_source=f"token_env:{binding.env_var}",
                )
        return None

    def map_legacy_principal(self, legacy_user: dict[str, object]) -> AccessPrincipal:
        """Map existing backend DashboardUser / ScannerClient dicts onto RBAC roles."""
        legacy_role = str(legacy_user.get("role", "")).strip().lower()
        username = str(legacy_user.get("username", "")).strip()
        if legacy_role == "scanner":
            return AccessPrincipal(
                actor=username or "scanner",
                base_role=self._config.legacy_scanner_role,
                auth_source="legacy_scanner",
            )
        return AccessPrincipal(
            actor=username or "operator",
            base_role=self._config.legacy_operator_role,
            auth_source="legacy_dashboard",
        )

    def resolve_operation(self, method: str, path: str) -> str | None:
        """Find configured operation name matching an HTTP method + path."""
        for pattern, op_name in self._config.route_operations.items():
            if match_route_pattern(pattern, method, path):
                return op_name
        return None

    def _finish(self, decision: AccessDecision) -> AccessDecision:
        if self._audit_recorder is not None:
            self._audit_recorder(decision)
        return decision

    def authorize(
        self,
        principal: AccessPrincipal | None,
        operation: str,
        *,
        mfa_code: str | None = None,
    ) -> AccessDecision:
        """Authorize a principal for an operation, applying JIT and MFA rules when enabled."""
        if not self._config.enabled:
            actor = principal.actor if principal is not None else "anonymous"
            role = principal.base_role if principal is not None else None
            return self._finish(
                AccessDecision(
                    allowed=True,
                    actor=actor,
                    operation=operation,
                    base_role=role,
                    effective_role=role,
                    reason="Access control flag disabled (pass-through)",
                    http_status=200,
                )
            )

        if principal is None:
            return self._finish(
                AccessDecision(
                    allowed=False,
                    actor="anonymous",
                    operation=operation,
                    base_role=None,
                    effective_role=None,
                    reason="Authentication required",
                    http_status=401,
                )
            )

        policy = self._config.operations.get(operation)
        if policy is None:
            if self._config.fail_closed_unmapped:
                return self._finish(
                    AccessDecision(
                        allowed=False,
                        actor=principal.actor,
                        operation=operation,
                        base_role=principal.base_role,
                        effective_role=principal.base_role,
                        reason=f"Operation {operation!r} is not mapped in policy (fail-closed)",
                        http_status=403,
                    )
                )
            return self._finish(
                AccessDecision(
                    allowed=True,
                    actor=principal.actor,
                    operation=operation,
                    base_role=principal.base_role,
                    effective_role=principal.base_role,
                    reason="Unmapped operation permitted by policy",
                    http_status=200,
                )
            )

        effective_role = principal.base_role
        jit_grant_id: str | None = None
        if self._config.jit.enabled and self._jit_lookup is not None and principal.base_role != Role.SCANNER:
            candidate_role, candidate_grant = self._jit_lookup(principal.actor, principal.base_role)
            if (
                candidate_grant is not None
                and candidate_role != Role.SCANNER
                and HUMAN_ROLE_RANK[candidate_role] > HUMAN_ROLE_RANK[principal.base_role]
            ):
                effective_role = candidate_role
                jit_grant_id = candidate_grant

        if not policy.permits(effective_role):
            return self._finish(
                AccessDecision(
                    allowed=False,
                    actor=principal.actor,
                    operation=operation,
                    base_role=principal.base_role,
                    effective_role=effective_role,
                    jit_grant_id=jit_grant_id,
                    reason=f"Role '{effective_role.value}' lacks permission for '{operation}'",
                    http_status=403,
                )
            )

        mfa_required = self._config.mfa.enabled and (
            policy.require_mfa or operation in self._config.mfa.required_operations
        )
        mfa_verified = False
        if mfa_required:
            if self._mfa_verifier is None:
                return self._finish(
                    AccessDecision(
                        allowed=False,
                        actor=principal.actor,
                        operation=operation,
                        base_role=principal.base_role,
                        effective_role=effective_role,
                        jit_grant_id=jit_grant_id,
                        reason="MFA verifier not configured for MFA-protected operation",
                        http_status=403,
                    )
                )
            ok, mfa_reason = self._mfa_verifier(principal.actor, mfa_code)
            if not ok:
                return self._finish(
                    AccessDecision(
                        allowed=False,
                        actor=principal.actor,
                        operation=operation,
                        base_role=principal.base_role,
                        effective_role=effective_role,
                        jit_grant_id=jit_grant_id,
                        reason=f"MFA verification failed: {mfa_reason}",
                        http_status=403,
                    )
                )
            mfa_verified = True

        return self._finish(
            AccessDecision(
                allowed=True,
                actor=principal.actor,
                operation=operation,
                base_role=principal.base_role,
                effective_role=effective_role,
                jit_grant_id=jit_grant_id,
                mfa_verified=mfa_verified,
                reason="Authorized",
                http_status=200,
            )
        )
