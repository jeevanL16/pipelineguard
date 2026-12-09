"""PipelineGuard Access Control package (Component 4: RBAC, JIT, MFA, Audit)."""

from security.access.audit import AccessAuditLogger, sanitize_access_text
from security.access.config import (
    AccessConfigError,
    AccessPolicyConfig,
    JitConfig,
    MfaConfig,
    TokenRoleBinding,
    load_access_policy_file,
    validate_access_policy,
)
from security.access.jit import JitGrantError, JitGrantRecord, JitGrantService
from security.access.mfa import MfaEnrollmentResult, MfaError, MfaService
from security.access.middleware import AccessControlMiddleware, depends_access, require_access
from security.access.models import (
    AccessDecision,
    AccessPrincipal,
    OperationPolicy,
    Role,
    role_satisfies,
)
from security.access.rbac import AccessEvaluator, timing_safe_equal

__all__ = [
    "AccessAuditLogger",
    "AccessConfigError",
    "AccessControlMiddleware",
    "AccessDecision",
    "AccessEvaluator",
    "AccessPolicyConfig",
    "AccessPrincipal",
    "JitConfig",
    "JitGrantError",
    "JitGrantRecord",
    "JitGrantService",
    "MfaConfig",
    "MfaEnrollmentResult",
    "MfaError",
    "MfaService",
    "OperationPolicy",
    "Role",
    "TokenRoleBinding",
    "depends_access",
    "load_access_policy_file",
    "require_access",
    "role_satisfies",
    "sanitize_access_text",
    "timing_safe_equal",
    "validate_access_policy",
]
