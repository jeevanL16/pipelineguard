"""Fail-closed configuration loader and validator for incident response policies."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from security.response.models import ActionKind
from security.response.providers import validate_api_base_url

VALID_SEVERITIES = frozenset({"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"})
_ALLOW_ENTRY_RE = re.compile(r"^[A-Za-z0-9._-]+/(?:\*|[A-Za-z0-9._-]+)$")
_ENV_VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_MAX_POLICY_BYTES = 256 * 1024
_ALLOWED_KEYS = frozenset(
    {
        "enabled",
        "dry_run",
        "github_api_base_url",
        "token_env_var",
        "evidence_dir",
        "allowed_repositories",
        "http_timeout_seconds",
        "rollback_mode",
        "allow_insecure_http",
        "cooldown_seconds",
        "rate_limit_max_actions",
        "rate_limit_window_seconds",
        "severity_actions",
    }
)


class ResponseConfigError(ValueError):
    """Raised when incident response configuration fails fail-closed validation."""


def _parse_bool_strict(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ResponseConfigError(f"Config field '{name}' must be a boolean")


def _parse_env_bool(env_name: str, fallback: bool) -> bool:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return fallback
    norm = raw.strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    raise ResponseConfigError(f"Environment variable '{env_name}' has invalid boolean value")


def _parse_positive_int(value: Any, name: str, *, allow_zero: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ResponseConfigError(f"Config field '{name}' must be an integer")
    minimum = 0 if allow_zero else 1
    if value < minimum:
        raise ResponseConfigError(f"Config field '{name}' must be >= {minimum}")
    return value


def _parse_timeout(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ResponseConfigError("Config field 'http_timeout_seconds' must be numeric")
    parsed = float(value)
    if not 0.5 <= parsed <= 60.0:
        raise ResponseConfigError("Config field 'http_timeout_seconds' must be between 0.5 and 60.0")
    return parsed


def _parse_allowlist(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ResponseConfigError("Config field 'allowed_repositories' must be a list")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise ResponseConfigError("Allowlist entries must be strings")
        entry = item.strip()
        if not _ALLOW_ENTRY_RE.fullmatch(entry):
            raise ResponseConfigError(f"Invalid allowlist repository pattern: {entry!r}")
        owner = entry.split("/", 1)[0]
        repo = entry.split("/", 1)[1]
        if owner in {".", ".."} or repo in {".", ".."}:
            raise ResponseConfigError(f"Allowlist pattern cannot contain dot segments: {entry!r}")
        lowered = entry.lower()
        if lowered not in seen:
            seen.add(lowered)
            cleaned.append(entry)
    return tuple(cleaned)


def _parse_severity_actions(raw: Any) -> dict[str, tuple[ActionKind, ...]]:
    if not isinstance(raw, Mapping):
        raise ResponseConfigError("Config field 'severity_actions' must be a mapping")
    parsed: dict[str, tuple[ActionKind, ...]] = {}
    for sev_key, raw_actions in raw.items():
        if not isinstance(sev_key, str):
            raise ResponseConfigError("Severity keys in 'severity_actions' must be strings")
        sev = sev_key.strip().upper()
        if sev not in VALID_SEVERITIES:
            raise ResponseConfigError(f"Unsupported severity in policy: {sev_key!r}")
        if not isinstance(raw_actions, list):
            raise ResponseConfigError(f"Actions for severity '{sev}' must be a list")
        ordered: list[ActionKind] = []
        seen_actions: set[ActionKind] = set()
        for act in raw_actions:
            if not isinstance(act, str):
                raise ResponseConfigError(f"Action entries for severity '{sev}' must be strings")
            try:
                kind = ActionKind(act.strip().lower())
            except ValueError as exc:
                raise ResponseConfigError(f"Unknown response action {act!r} for severity '{sev}'") from exc
            if kind in seen_actions:
                raise ResponseConfigError(f"Duplicate action {kind.value!r} for severity '{sev}'")
            seen_actions.add(kind)
            ordered.append(kind)
        parsed[sev] = tuple(ordered)
    return parsed


@dataclass(frozen=True)
class ResponsePolicyConfig:
    """Validated, fail-closed incident response configuration."""

    enabled: bool = False
    dry_run: bool = True
    github_api_base_url: str = ""
    token_env_var: str = ""
    evidence_dir: str = ""
    allowed_repositories: tuple[str, ...] = ()
    http_timeout_seconds: float = 10.0
    rollback_mode: str = "deployments"
    allow_insecure_http: bool = False
    cooldown_seconds: int = 0
    rate_limit_max_actions: int = 0
    rate_limit_window_seconds: int = 0
    severity_actions: dict[str, tuple[ActionKind, ...]] = field(default_factory=dict)

    def is_repo_allowed(self, repository: str) -> bool:
        """Return True only if repository matches the non-empty allowlist."""
        if not self.allowed_repositories or "/" not in repository:
            return False
        candidate = repository.strip().lower()
        cand_owner = candidate.split("/", 1)[0]
        for pattern in self.allowed_repositories:
            pat_lower = pattern.lower()
            if pat_lower.endswith("/*"):
                if cand_owner == pat_lower[:-2]:
                    return True
            elif candidate == pat_lower:
                return True
        return False

    def read_api_token(self) -> str:
        """Dynamically resolve the configured environment token without storing it in state."""
        if not self.token_env_var:
            return ""
        return os.getenv(self.token_env_var, "").strip()


def validate_policy_mapping(data: Mapping[str, Any]) -> ResponsePolicyConfig:
    """Validate an untrusted config mapping and apply environment overrides fail-closed."""
    unknown = set(data.keys()) - _ALLOWED_KEYS
    if unknown:
        raise ResponseConfigError(f"Unknown configuration key(s): {', '.join(sorted(unknown))}")

    enabled = _parse_env_bool(
        "PIPELINEGUARD_RESPONSE_ENABLED",
        _parse_bool_strict(data.get("enabled", False), "enabled"),
    )
    dry_run = _parse_env_bool(
        "PIPELINEGUARD_RESPONSE_DRY_RUN",
        _parse_bool_strict(data.get("dry_run", True), "dry_run"),
    )
    allow_insecure_http = _parse_bool_strict(
        data.get("allow_insecure_http", False),
        "allow_insecure_http",
    )

    raw_url = os.getenv("PIPELINEGUARD_RESPONSE_GITHUB_API_URL")
    if raw_url is None or not raw_url.strip():
        raw_url_val = data.get("github_api_base_url", "")
        if not isinstance(raw_url_val, str):
            raise ResponseConfigError("Config field 'github_api_base_url' must be a string")
        raw_url = raw_url_val.strip()
    else:
        raw_url = raw_url.strip()

    if raw_url:
        try:
            api_base_url = validate_api_base_url(raw_url, allow_insecure_http=allow_insecure_http)
        except ValueError as exc:
            raise ResponseConfigError(str(exc)) from exc
    else:
        api_base_url = ""

    raw_token_env = os.getenv("PIPELINEGUARD_RESPONSE_TOKEN_ENV")
    if raw_token_env is None or not raw_token_env.strip():
        token_env_val = data.get("token_env_var", "")
        if not isinstance(token_env_val, str):
            raise ResponseConfigError("Config field 'token_env_var' must be a string")
        token_env = token_env_val.strip()
    else:
        token_env = raw_token_env.strip()

    if token_env and not _ENV_VAR_NAME_RE.fullmatch(token_env):
        raise ResponseConfigError("Config field 'token_env_var' must be a valid uppercase env var name")

    raw_evidence = os.getenv("PIPELINEGUARD_RESPONSE_EVIDENCE_DIR")
    if raw_evidence is None or not raw_evidence.strip():
        evidence_val = data.get("evidence_dir", "")
        if not isinstance(evidence_val, str):
            raise ResponseConfigError("Config field 'evidence_dir' must be a string")
        evidence_dir = evidence_val.strip()
    else:
        evidence_dir = raw_evidence.strip()

    rollback_mode_val = data.get("rollback_mode", "deployments")
    if not isinstance(rollback_mode_val, str) or rollback_mode_val not in {"deployments", "workflow_dispatch"}:
        raise ResponseConfigError("Config field 'rollback_mode' must be 'deployments' or 'workflow_dispatch'")

    timeout = _parse_timeout(data.get("http_timeout_seconds", 10.0))
    cooldown = _parse_positive_int(data.get("cooldown_seconds", 0), "cooldown_seconds", allow_zero=True)
    max_actions = _parse_positive_int(
        data.get("rate_limit_max_actions", 0), "rate_limit_max_actions", allow_zero=True
    )
    window_seconds = _parse_positive_int(
        data.get("rate_limit_window_seconds", 0), "rate_limit_window_seconds", allow_zero=True
    )
    if (max_actions > 0 and window_seconds <= 0) or (window_seconds > 0 and max_actions <= 0):
        raise ResponseConfigError(
            "rate_limit_max_actions and rate_limit_window_seconds must both be > 0 when rate limiting is set"
        )

    allowlist = _parse_allowlist(data.get("allowed_repositories"))
    severity_actions = _parse_severity_actions(data.get("severity_actions", {}))

    if enabled:
        if ActionKind.COLLECT_FORENSICS in {act for acts in severity_actions.values() for act in acts} and not evidence_dir:
            raise ResponseConfigError("evidence_dir is required when collect_forensics is configured")
        if max_actions <= 0 or window_seconds <= 0:
            raise ResponseConfigError("Explicit positive rate limit bounds are required when response is enabled")

    return ResponsePolicyConfig(
        enabled=enabled,
        dry_run=dry_run,
        github_api_base_url=api_base_url,
        token_env_var=token_env,
        evidence_dir=evidence_dir,
        allowed_repositories=allowlist,
        http_timeout_seconds=timeout,
        rollback_mode=rollback_mode_val,
        allow_insecure_http=allow_insecure_http,
        cooldown_seconds=cooldown,
        rate_limit_max_actions=max_actions,
        rate_limit_window_seconds=window_seconds,
        severity_actions=severity_actions,
    )


def load_policy_file(path: str | Path) -> ResponsePolicyConfig:
    """Safely load and validate a YAML incident response policy file (rejecting symlinks)."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        raise ResponseConfigError("Policy config path must point to a regular non-symlink file")
    raw_bytes = target.read_bytes()
    if len(raw_bytes) > _MAX_POLICY_BYTES:
        raise ResponseConfigError("Policy config file exceeds maximum allowed size")
    try:
        parsed = yaml.safe_load(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ResponseConfigError("Policy config file contains invalid YAML") from exc
    if not isinstance(parsed, Mapping):
        raise ResponseConfigError("Policy config root document must be a YAML mapping")
    return validate_policy_mapping(parsed)
