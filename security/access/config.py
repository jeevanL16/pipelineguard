"""Fail-closed configuration loader and validator for RBAC, JIT, and MFA policy."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from security.access.models import OperationPolicy, Role

_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_OP_NAME_RE = re.compile(r"^[a-z][a-z0-9_:-]{1,63}$")
_ROUTE_KEY_RE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE)\s+/[^\s]{1,200}$")
_MAX_POLICY_BYTES = 256 * 1024

_ALLOWED_TOP_KEYS = frozenset(
    {
        "enabled",
        "fail_closed_unmapped",
        "operations",
        "route_operations",
        "token_env_roles",
        "legacy_operator_role",
        "legacy_scanner_role",
        "jit",
        "mfa",
    }
)
_ALLOWED_OP_KEYS = frozenset({"min_role", "allowed_roles", "require_mfa"})
_ALLOWED_JIT_KEYS = frozenset({"enabled", "max_duration_seconds", "allow_self_approval_non_admin"})
_ALLOWED_MFA_KEYS = frozenset(
    {"enabled", "encryption_key_env_var", "valid_window", "issuer", "required_operations"}
)


class AccessConfigError(ValueError):
    """Raised when access policy configuration is malformed or unsafe."""


def _parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise AccessConfigError(f"Field '{name}' must be a boolean")


def _parse_env_bool(env_name: str, fallback: bool) -> bool:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return fallback
    norm = raw.strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    raise AccessConfigError(f"Environment variable '{env_name}' has invalid boolean value")


def _parse_role(value: Any, context: str) -> Role:
    if not isinstance(value, str):
        raise AccessConfigError(f"Role in '{context}' must be a string")
    try:
        return Role(value.strip().lower())
    except ValueError as exc:
        raise AccessConfigError(f"Unsupported role {value!r} in '{context}'") from exc


def _parse_int_range(value: Any, name: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AccessConfigError(f"Field '{name}' must be an integer")
    if not minimum <= value <= maximum:
        raise AccessConfigError(f"Field '{name}' must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class JitConfig:
    """Just-in-time elevation settings."""

    enabled: bool = False
    max_duration_seconds: int = 3600
    allow_self_approval_non_admin: bool = True


@dataclass(frozen=True)
class MfaConfig:
    """TOTP multi-factor authentication settings."""

    enabled: bool = False
    encryption_key_env_var: str = ""
    valid_window: int = 1
    issuer: str = "PipelineGuard"
    required_operations: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class TokenRoleBinding:
    """Environment-backed token binding to an actor and role."""

    env_var: str
    actor: str
    role: Role


@dataclass(frozen=True)
class AccessPolicyConfig:
    """Validated access control policy (all enforcement OFF by default)."""

    enabled: bool = False
    fail_closed_unmapped: bool = True
    operations: dict[str, OperationPolicy] = field(default_factory=dict)
    route_operations: dict[str, str] = field(default_factory=dict)
    token_bindings: tuple[TokenRoleBinding, ...] = ()
    legacy_operator_role: Role = Role.OPERATOR
    legacy_scanner_role: Role = Role.SCANNER
    jit: JitConfig = field(default_factory=JitConfig)
    mfa: MfaConfig = field(default_factory=MfaConfig)


def _parse_operations(raw: Any) -> dict[str, OperationPolicy]:
    if not isinstance(raw, Mapping):
        raise AccessConfigError("Field 'operations' must be a mapping")
    ops: dict[str, OperationPolicy] = {}
    for op_name, rule_raw in raw.items():
        if not isinstance(op_name, str) or not _OP_NAME_RE.fullmatch(op_name):
            raise AccessConfigError(f"Invalid operation name: {op_name!r}")
        if not isinstance(rule_raw, Mapping):
            raise AccessConfigError(f"Operation '{op_name}' must map to a dict")
        unknown_op_keys = set(rule_raw.keys()) - _ALLOWED_OP_KEYS
        if unknown_op_keys:
            raise AccessConfigError(
                f"Unknown keys in operation '{op_name}': {', '.join(sorted(unknown_op_keys))}"
            )
        min_role = _parse_role(rule_raw["min_role"], op_name) if "min_role" in rule_raw else None
        allowed_roles: set[Role] = set()
        if "allowed_roles" in rule_raw:
            raw_allowed = rule_raw["allowed_roles"]
            if not isinstance(raw_allowed, list) or not raw_allowed:
                raise AccessConfigError(f"allowed_roles for '{op_name}' must be a non-empty list")
            allowed_roles = {_parse_role(r, op_name) for r in raw_allowed}
        if min_role is None and not allowed_roles:
            raise AccessConfigError(f"Operation '{op_name}' must define min_role or allowed_roles")
        req_mfa = _parse_bool(rule_raw.get("require_mfa", False), f"{op_name}.require_mfa")
        ops[op_name] = OperationPolicy(
            operation=op_name,
            min_role=min_role,
            allowed_roles=frozenset(allowed_roles),
            require_mfa=req_mfa,
        )
    return ops


def _parse_route_operations(raw: Any, known_ops: Mapping[str, OperationPolicy]) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise AccessConfigError("Field 'route_operations' must be a mapping")
    routes: dict[str, str] = {}
    for route_key, op_name in raw.items():
        if not isinstance(route_key, str) or not _ROUTE_KEY_RE.fullmatch(route_key.strip()):
            raise AccessConfigError(f"Invalid route_operations key: {route_key!r}")
        if not isinstance(op_name, str) or op_name not in known_ops:
            raise AccessConfigError(f"route_operations references unknown operation: {op_name!r}")
        routes[route_key.strip()] = op_name
    return routes


def _parse_token_bindings(raw: Any) -> tuple[TokenRoleBinding, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, Mapping):
        raise AccessConfigError("Field 'token_env_roles' must be a mapping")
    bindings: list[TokenRoleBinding] = []
    for env_name, spec in raw.items():
        if not isinstance(env_name, str) or not _ENV_NAME_RE.fullmatch(env_name):
            raise AccessConfigError(f"Invalid token env var name: {env_name!r}")
        if isinstance(spec, str):
            actor = env_name.lower()
            role = _parse_role(spec, env_name)
        elif isinstance(spec, Mapping):
            raw_actor = spec.get("actor", env_name.lower())
            if not isinstance(raw_actor, str) or not raw_actor.strip():
                raise AccessConfigError(f"Invalid actor for token '{env_name}'")
            actor = raw_actor.strip()
            role = _parse_role(spec.get("role"), env_name)
        else:
            raise AccessConfigError(f"Token binding '{env_name}' must be role string or mapping")
        bindings.append(TokenRoleBinding(env_var=env_name, actor=actor, role=role))
    return tuple(bindings)


def validate_access_policy(data: Mapping[str, Any]) -> AccessPolicyConfig:
    """Validate an untrusted access policy mapping fail-closed."""
    unknown = set(data.keys()) - _ALLOWED_TOP_KEYS
    if unknown:
        raise AccessConfigError(f"Unknown configuration key(s): {', '.join(sorted(unknown))}")

    enabled = _parse_env_bool(
        "PIPELINEGUARD_ACCESS_ENABLED",
        _parse_bool(data.get("enabled", False), "enabled"),
    )
    fail_closed_unmapped = _parse_bool(data.get("fail_closed_unmapped", True), "fail_closed_unmapped")
    operations = _parse_operations(data.get("operations", {}))
    route_operations = _parse_route_operations(data.get("route_operations", {}), operations)
    token_bindings = _parse_token_bindings(data.get("token_env_roles"))
    legacy_op = _parse_role(data.get("legacy_operator_role", "operator"), "legacy_operator_role")
    legacy_scan = _parse_role(data.get("legacy_scanner_role", "scanner"), "legacy_scanner_role")

    jit_raw = data.get("jit", {})
    if not isinstance(jit_raw, Mapping):
        raise AccessConfigError("Field 'jit' must be a mapping")
    unknown_jit = set(jit_raw.keys()) - _ALLOWED_JIT_KEYS
    if unknown_jit:
        raise AccessConfigError(f"Unknown jit key(s): {', '.join(sorted(unknown_jit))}")
    jit_cfg = JitConfig(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_JIT_ENABLED",
            _parse_bool(jit_raw.get("enabled", False), "jit.enabled"),
        ),
        max_duration_seconds=_parse_int_range(
            jit_raw.get("max_duration_seconds", 3600),
            "jit.max_duration_seconds",
            minimum=1,
            maximum=86400,
        ),
        allow_self_approval_non_admin=_parse_bool(
            jit_raw.get("allow_self_approval_non_admin", True),
            "jit.allow_self_approval_non_admin",
        ),
    )

    mfa_raw = data.get("mfa", {})
    if not isinstance(mfa_raw, Mapping):
        raise AccessConfigError("Field 'mfa' must be a mapping")
    unknown_mfa = set(mfa_raw.keys()) - _ALLOWED_MFA_KEYS
    if unknown_mfa:
        raise AccessConfigError(f"Unknown mfa key(s): {', '.join(sorted(unknown_mfa))}")
    key_env = str(mfa_raw.get("encryption_key_env_var", "")).strip()
    if key_env and not _ENV_NAME_RE.fullmatch(key_env):
        raise AccessConfigError("Field 'mfa.encryption_key_env_var' must be an uppercase env var name")
    issuer = str(mfa_raw.get("issuer", "PipelineGuard")).strip() or "PipelineGuard"
    raw_req_ops = mfa_raw.get("required_operations", [])
    if not isinstance(raw_req_ops, list) or any(not isinstance(item, str) for item in raw_req_ops):
        raise AccessConfigError("Field 'mfa.required_operations' must be a list of strings")

    mfa_enabled = _parse_env_bool(
        "PIPELINEGUARD_MFA_ENABLED",
        _parse_bool(mfa_raw.get("enabled", False), "mfa.enabled"),
    )
    if mfa_enabled and not key_env:
        raise AccessConfigError("mfa.encryption_key_env_var is required when mfa.enabled is true")

    mfa_cfg = MfaConfig(
        enabled=mfa_enabled,
        encryption_key_env_var=key_env,
        valid_window=_parse_int_range(
            mfa_raw.get("valid_window", 1),
            "mfa.valid_window",
            minimum=0,
            maximum=5,
        ),
        issuer=issuer,
        required_operations=frozenset(op.strip() for op in raw_req_ops if op.strip()),
    )

    return AccessPolicyConfig(
        enabled=enabled,
        fail_closed_unmapped=fail_closed_unmapped,
        operations=operations,
        route_operations=route_operations,
        token_bindings=token_bindings,
        legacy_operator_role=legacy_op,
        legacy_scanner_role=legacy_scan,
        jit=jit_cfg,
        mfa=mfa_cfg,
    )


def load_access_policy_file(path: str | Path) -> AccessPolicyConfig:
    """Safely load and validate an access YAML file (rejecting symlinks and oversized files)."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        raise AccessConfigError("Access policy path must point to a regular non-symlink file")
    raw = target.read_bytes()
    if len(raw) > _MAX_POLICY_BYTES:
        raise AccessConfigError("Access policy file exceeds maximum allowed size")
    try:
        parsed = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise AccessConfigError("Access policy file contains invalid YAML") from exc
    if not isinstance(parsed, Mapping):
        raise AccessConfigError("Access policy root document must be a YAML mapping")
    return validate_access_policy(parsed)
