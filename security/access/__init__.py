"""PipelineGuard Access Control package (Component 4: RBAC, JIT, MFA, Audit)."""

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
    "timing_safe_equal",
    "validate_access_policy",
]
