"""Fail-closed configuration loader for log/env scanning, secret backends, and rotation."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_MAX_POLICY_BYTES = 256 * 1024
_ALLOWED_TOP_KEYS = frozenset({"enabled", "dry_run", "scanner", "backends", "rotation"})


class SecretsProtectionConfigError(ValueError):
    """Raised when secrets protection configuration fails validation."""


def _parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise SecretsProtectionConfigError(f"Field '{name}' must be a boolean")


def _parse_env_bool(env_name: str, fallback: bool) -> bool:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return fallback
    norm = raw.strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    raise SecretsProtectionConfigError(f"Environment variable '{env_name}' has invalid boolean value")


def _parse_int(value: Any, name: str, *, minimum: int, maximum: int, default: int) -> int:
    val = default if value is None else value
    if isinstance(val, bool) or not isinstance(val, int):
        raise SecretsProtectionConfigError(f"Field '{name}' must be an integer")
    if not minimum <= val <= maximum:
        raise SecretsProtectionConfigError(f"Field '{name}' must be between {minimum} and {maximum}")
    return val


def _parse_float(value: Any, name: str, *, minimum: float, maximum: float, default: float) -> float:
    val = default if value is None else value
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise SecretsProtectionConfigError(f"Field '{name}' must be numeric")
    parsed = float(val)
    if not minimum <= parsed <= maximum:
        raise SecretsProtectionConfigError(f"Field '{name}' must be between {minimum} and {maximum}")
    return parsed


def _parse_str_tuple(raw: Any, name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or any(not isinstance(item, str) or not item.strip() for item in raw):
        raise SecretsProtectionConfigError(f"Field '{name}' must be a list of non-empty strings")
    return tuple(item.strip() for item in raw)


def _validate_url(raw: str, name: str, *, allow_insecure_http: bool = False) -> str:
    cleaned = raw.strip().rstrip("/")
    if not cleaned:
        return ""
    if any(ch.isspace() for ch in cleaned) or "\\" in cleaned:
        raise SecretsProtectionConfigError(f"URL '{name}' contains whitespace or backslashes")
    parsed = urlsplit(cleaned)
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise SecretsProtectionConfigError(f"URL '{name}' must not embed credentials, query, or fragment")
    if not parsed.hostname:
        raise SecretsProtectionConfigError(f"URL '{name}' must specify a hostname")
    if parsed.scheme == "https":
        return cleaned
    if allow_insecure_http and parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        return cleaned
    raise SecretsProtectionConfigError(f"URL '{name}' must use https")


@dataclass(frozen=True)
class LogScannerConfig:
    """Bounded streaming log and env scanner configuration."""

    enabled: bool = False
    max_line_length: int = 8192
    chunk_overlap_chars: int = 256
    max_findings: int = 500
    entropy_threshold: float = 4.2
    min_entropy_token_length: int = 20
    max_entropy_token_length: int = 128
    preview_mode: str = "none"
    fingerprint_salt_env_var: str = ""
    env_key_hints: tuple[str, ...] = ()
    env_key_allowlist: tuple[str, ...] = ()
    allowlist_regexes: tuple[str, ...] = ()
    allowlist_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class VaultBackendConfig:
    """HashiCorp Vault HTTP backend settings."""

    enabled: bool = False
    address: str = ""
    mount_path: str = "secret"
    kv_version: int = 2
    token_env_var: str = ""
    token_file_path: str = ""
    namespace: str = ""
    timeout_seconds: float = 10.0
    max_retries: int = 2
    tls_verify: bool = True
    allow_insecure_http: bool = False


@dataclass(frozen=True)
class AwsSecretsBackendConfig:
    """AWS Secrets Manager backend settings."""

    enabled: bool = False
    region_name: str = ""
    endpoint_url: str = ""
    timeout_seconds: float = 10.0
    max_retries: int = 2


@dataclass(frozen=True)
class AzureKeyVaultBackendConfig:
    """Azure Key Vault Secrets backend settings."""

    enabled: bool = False
    vault_url: str = ""
    timeout_seconds: float = 10.0
    max_retries: int = 2


@dataclass(frozen=True)
class RotationPolicyConfig:
    """Automated secret rotation/revocation workflow policy settings."""

    enabled: bool = False
    dry_run: bool = True
    require_mfa: bool = False
    cooldown_seconds: int = 300
    rate_limit_max_actions: int = 10
    rate_limit_window_seconds: int = 60
    allowed_secret_targets: tuple[str, ...] = ()


@dataclass(frozen=True)
class SecretsProtectionConfig:
    """Top-level configuration for Phase E secrets protection."""

    enabled: bool = False
    dry_run: bool = True
    scanner: LogScannerConfig = field(default_factory=LogScannerConfig)
    vault: VaultBackendConfig = field(default_factory=VaultBackendConfig)
    aws: AwsSecretsBackendConfig = field(default_factory=AwsSecretsBackendConfig)
    azure: AzureKeyVaultBackendConfig = field(default_factory=AzureKeyVaultBackendConfig)
    rotation: RotationPolicyConfig = field(default_factory=RotationPolicyConfig)


def validate_secrets_config(data: Mapping[str, Any]) -> SecretsProtectionConfig:
    """Validate an untrusted secrets protection config mapping fail-closed."""
    unknown = set(data.keys()) - _ALLOWED_TOP_KEYS
    if unknown:
        raise SecretsProtectionConfigError(f"Unknown config key(s): {', '.join(sorted(unknown))}")

    enabled = _parse_env_bool(
        "PIPELINEGUARD_SECRETS_PROTECTION_ENABLED",
        _parse_bool(data.get("enabled", False), "enabled"),
    )
    dry_run = _parse_env_bool(
        "PIPELINEGUARD_SECRETS_PROTECTION_DRY_RUN",
        _parse_bool(data.get("dry_run", True), "dry_run"),
    )

    sc_raw = data.get("scanner", {})
    if not isinstance(sc_raw, Mapping):
        raise SecretsProtectionConfigError("Field 'scanner' must be a mapping")
    preview_mode = str(sc_raw.get("preview_mode", "none")).strip().lower()
    if preview_mode not in {"none", "masked"}:
        raise SecretsProtectionConfigError("scanner.preview_mode must be 'none' or 'masked'")
    salt_env = str(sc_raw.get("fingerprint_salt_env_var", "")).strip()
    if salt_env and not _ENV_NAME_RE.fullmatch(salt_env):
        raise SecretsProtectionConfigError("scanner.fingerprint_salt_env_var must be an uppercase env var")

    allowlist_regexes = _parse_str_tuple(sc_raw.get("allowlist_regexes"), "scanner.allowlist_regexes")
    for pattern in allowlist_regexes:
        if len(pattern) > 256:
            raise SecretsProtectionConfigError("Allowlist regex pattern exceeds max length 256")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise SecretsProtectionConfigError(f"Invalid allowlist regex {pattern!r}") from exc

    scanner_cfg = LogScannerConfig(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_LOG_SCANNER_ENABLED",
            _parse_bool(sc_raw.get("enabled", False), "scanner.enabled"),
        ),
        max_line_length=_parse_int(sc_raw.get("max_line_length"), "scanner.max_line_length", minimum=64, maximum=1_048_576, default=8192),
        chunk_overlap_chars=_parse_int(sc_raw.get("chunk_overlap_chars"), "scanner.chunk_overlap_chars", minimum=32, maximum=4096, default=256),
        max_findings=_parse_int(sc_raw.get("max_findings"), "scanner.max_findings", minimum=1, maximum=10_000, default=500),
        entropy_threshold=_parse_float(sc_raw.get("entropy_threshold"), "scanner.entropy_threshold", minimum=2.0, maximum=8.0, default=4.2),
        min_entropy_token_length=_parse_int(sc_raw.get("min_entropy_token_length"), "scanner.min_entropy_token_length", minimum=8, maximum=64, default=20),
        max_entropy_token_length=_parse_int(sc_raw.get("max_entropy_token_length"), "scanner.max_entropy_token_length", minimum=32, maximum=512, default=128),
        preview_mode=preview_mode,
        fingerprint_salt_env_var=salt_env,
        env_key_hints=_parse_str_tuple(sc_raw.get("env_key_hints"), "scanner.env_key_hints"),
        env_key_allowlist=_parse_str_tuple(sc_raw.get("env_key_allowlist"), "scanner.env_key_allowlist"),
        allowlist_regexes=allowlist_regexes,
        allowlist_paths=_parse_str_tuple(sc_raw.get("allowlist_paths"), "scanner.allowlist_paths"),
    )

    backends_raw = data.get("backends", {})
    if not isinstance(backends_raw, Mapping):
        raise SecretsProtectionConfigError("Field 'backends' must be a mapping")

    v_raw = backends_raw.get("vault", {})
    if not isinstance(v_raw, Mapping):
        raise SecretsProtectionConfigError("backends.vault must be a mapping")
    v_allow_http = _parse_bool(v_raw.get("allow_insecure_http", False), "vault.allow_insecure_http")
    v_env_addr = os.getenv("PIPELINEGUARD_VAULT_ADDR", "").strip()
    v_addr = _validate_url(v_env_addr or str(v_raw.get("address", "")), "vault.address", allow_insecure_http=v_allow_http)
    v_tok_env = str(v_raw.get("token_env_var", "")).strip()
    if v_tok_env and not _ENV_NAME_RE.fullmatch(v_tok_env):
        raise SecretsProtectionConfigError("vault.token_env_var must be an uppercase env var")
    vault_cfg = VaultBackendConfig(
        enabled=_parse_bool(v_raw.get("enabled", False), "vault.enabled"),
        address=v_addr,
        mount_path=str(v_raw.get("mount_path", "secret")).strip("/") or "secret",
        kv_version=_parse_int(v_raw.get("kv_version"), "vault.kv_version", minimum=1, maximum=2, default=2),
        token_env_var=v_tok_env,
        token_file_path=str(v_raw.get("token_file_path", "")).strip(),
        namespace=str(v_raw.get("namespace", "")).strip(),
        timeout_seconds=_parse_float(v_raw.get("timeout_seconds"), "vault.timeout_seconds", minimum=0.5, maximum=120.0, default=10.0),
        max_retries=_parse_int(v_raw.get("max_retries"), "vault.max_retries", minimum=0, maximum=5, default=2),
        tls_verify=_parse_bool(v_raw.get("tls_verify", True), "vault.tls_verify"),
        allow_insecure_http=v_allow_http,
    )

    aws_raw = backends_raw.get("aws_secrets_manager", {})
    if not isinstance(aws_raw, Mapping):
        raise SecretsProtectionConfigError("backends.aws_secrets_manager must be a mapping")
    aws_cfg = AwsSecretsBackendConfig(
        enabled=_parse_bool(aws_raw.get("enabled", False), "aws.enabled"),
        region_name=str(aws_raw.get("region_name", "")).strip(),
        endpoint_url=_validate_url(str(aws_raw.get("endpoint_url", "")), "aws.endpoint_url", allow_insecure_http=True),
        timeout_seconds=_parse_float(aws_raw.get("timeout_seconds"), "aws.timeout_seconds", minimum=0.5, maximum=120.0, default=10.0),
        max_retries=_parse_int(aws_raw.get("max_retries"), "aws.max_retries", minimum=0, maximum=5, default=2),
    )

    az_raw = backends_raw.get("azure_key_vault", {})
    if not isinstance(az_raw, Mapping):
        raise SecretsProtectionConfigError("backends.azure_key_vault must be a mapping")
    az_cfg = AzureKeyVaultBackendConfig(
        enabled=_parse_bool(az_raw.get("enabled", False), "azure.enabled"),
        vault_url=_validate_url(str(az_raw.get("vault_url", "")), "azure.vault_url"),
        timeout_seconds=_parse_float(az_raw.get("timeout_seconds"), "azure.timeout_seconds", minimum=0.5, maximum=120.0, default=10.0),
        max_retries=_parse_int(az_raw.get("max_retries"), "azure.max_retries", minimum=0, maximum=5, default=2),
    )

    rot_raw = data.get("rotation", {})
    if not isinstance(rot_raw, Mapping):
        raise SecretsProtectionConfigError("Field 'rotation' must be a mapping")
    rot_cfg = RotationPolicyConfig(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_ROTATION_ENABLED",
            _parse_bool(rot_raw.get("enabled", False), "rotation.enabled"),
        ),
        dry_run=_parse_env_bool(
            "PIPELINEGUARD_ROTATION_DRY_RUN",
            _parse_bool(rot_raw.get("dry_run", True), "rotation.dry_run"),
        ),
        require_mfa=_parse_bool(rot_raw.get("require_mfa", False), "rotation.require_mfa"),
        cooldown_seconds=_parse_int(rot_raw.get("cooldown_seconds"), "rotation.cooldown_seconds", minimum=0, maximum=86400, default=300),
        rate_limit_max_actions=_parse_int(rot_raw.get("rate_limit_max_actions"), "rotation.rate_limit_max_actions", minimum=1, maximum=1000, default=10),
        rate_limit_window_seconds=_parse_int(rot_raw.get("rate_limit_window_seconds"), "rotation.rate_limit_window_seconds", minimum=1, maximum=86400, default=60),
        allowed_secret_targets=_parse_str_tuple(rot_raw.get("allowed_secret_targets"), "rotation.allowed_secret_targets"),
    )

    return SecretsProtectionConfig(
        enabled=enabled,
        dry_run=dry_run,
        scanner=scanner_cfg,
        vault=vault_cfg,
        aws=aws_cfg,
        azure=az_cfg,
        rotation=rot_cfg,
    )


def load_secrets_config_file(path: str | Path) -> SecretsProtectionConfig:
    """Safely load secrets protection YAML file (rejecting symlinks and oversized files)."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        raise SecretsProtectionConfigError("Secrets config path must point to a regular non-symlink file")
    raw = target.read_bytes()
    if len(raw) > _MAX_POLICY_BYTES:
        raise SecretsProtectionConfigError("Secrets config exceeds max allowed size")
    try:
        parsed = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise SecretsProtectionConfigError("Secrets config contains invalid YAML") from exc
    if not isinstance(parsed, Mapping):
        raise SecretsProtectionConfigError("Secrets config root must be a YAML mapping")
    return validate_secrets_config(parsed)
