"""Fail-closed configuration loader for signing, SLSA provenance, and registry adapters."""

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
_DIGEST_ALGS = frozenset({"sha256", "sha384", "sha512"})
_ALLOWED_TOP_KEYS = frozenset({"enabled", "cosign", "ed25519", "provenance", "registries"})


class ArtifactIntegrityConfigError(ValueError):
    """Raised when artifact integrity configuration is invalid or unsafe."""


def _parse_bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ArtifactIntegrityConfigError(f"Field '{name}' must be a boolean")


def _parse_env_bool(env_name: str, fallback: bool) -> bool:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return fallback
    norm = raw.strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    raise ArtifactIntegrityConfigError(f"Env var '{env_name}' has invalid boolean value")


def _validate_https_url(raw: str, name: str, *, allow_insecure_http: bool = False) -> str:
    cleaned = raw.strip().rstrip("/")
    if not cleaned:
        return ""
    if any(ch.isspace() for ch in cleaned) or "\\" in cleaned:
        raise ArtifactIntegrityConfigError(f"URL field '{name}' contains invalid whitespace or backslashes")
    parsed = urlsplit(cleaned)
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ArtifactIntegrityConfigError(f"URL field '{name}' must not embed credentials, query, or fragment")
    if not parsed.hostname:
        raise ArtifactIntegrityConfigError(f"URL field '{name}' must specify a hostname")
    if parsed.scheme == "https":
        return cleaned
    if allow_insecure_http and parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        return cleaned
    raise ArtifactIntegrityConfigError(f"URL field '{name}' must use https")


def _parse_str_tuple(raw: Any, name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or any(not isinstance(item, str) or not item.strip() for item in raw):
        raise ArtifactIntegrityConfigError(f"Field '{name}' must be a list of non-empty strings")
    return tuple(item.strip() for item in raw)


def _parse_timeout(raw: Any, name: str, *, default: float = 30.0) -> float:
    val = default if raw is None else raw
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ArtifactIntegrityConfigError(f"Field '{name}' must be numeric")
    parsed = float(val)
    if not 0.5 <= parsed <= 300.0:
        raise ArtifactIntegrityConfigError(f"Field '{name}' must be between 0.5 and 300.0")
    return parsed


def _parse_int(raw: Any, name: str, *, minimum: int, maximum: int, default: int) -> int:
    val = default if raw is None else raw
    if isinstance(val, bool) or not isinstance(val, int):
        raise ArtifactIntegrityConfigError(f"Field '{name}' must be an integer")
    if not minimum <= val <= maximum:
        raise ArtifactIntegrityConfigError(f"Field '{name}' must be between {minimum} and {maximum}")
    return val


@dataclass(frozen=True)
class CosignConfig:
    """Configuration for Sigstore Cosign signing and verification."""

    enabled: bool = False
    binary_path: str = "cosign"
    mode: str = "keyless"
    key_ref: str = ""
    oidc_issuer: str = ""
    expected_identity: str = ""
    rekor_url: str = ""
    timeout_seconds: float = 30.0


@dataclass(frozen=True)
class Ed25519Config:
    """Configuration for LocalEd25519Signer."""

    enabled: bool = False
    private_key_path: str = ""
    public_key_path: str = ""
    private_key_env_var: str = ""
    public_key_env_var: str = ""
    enforce_posix_permissions: bool = True


@dataclass(frozen=True)
class ProvenancePolicyConfig:
    """Configuration policy for in-toto/SLSA provenance validation."""

    enabled: bool = False
    allowed_builders: tuple[str, ...] = ()
    allowed_source_repos: tuple[str, ...] = ()
    allowed_refs: tuple[str, ...] = ()
    min_digest_algorithm: str = "sha256"
    require_commit_sha: bool = True
    required_slsa_level: int = 1


@dataclass(frozen=True)
class RegistryConfig:
    """Configuration for a single artifact registry adapter."""

    enabled: bool = False
    provider: str = ""
    base_url: str = ""
    repository_name: str = ""
    domain_name: str = ""
    token_env_var: str = ""
    timeout_seconds: float = 30.0
    max_artifact_bytes: int = 104_857_600
    tls_verify: bool = True
    enforce_immutability: bool = True
    allow_insecure_http: bool = False

    def read_token(self) -> str:
        """Read registry credential dynamically from configured env var."""
        if not self.token_env_var:
            return ""
        return os.getenv(self.token_env_var, "").strip()


@dataclass(frozen=True)
class ArtifactIntegrityConfig:
    """Top-level configuration for D1-D3 artifact integrity capabilities."""

    enabled: bool = False
    cosign: CosignConfig = field(default_factory=CosignConfig)
    ed25519: Ed25519Config = field(default_factory=Ed25519Config)
    provenance: ProvenancePolicyConfig = field(default_factory=ProvenancePolicyConfig)
    registries: dict[str, RegistryConfig] = field(default_factory=dict)


def validate_integrity_config(data: Mapping[str, Any]) -> ArtifactIntegrityConfig:
    """Validate an artifact integrity policy mapping fail-closed."""
    unknown = set(data.keys()) - _ALLOWED_TOP_KEYS
    if unknown:
        raise ArtifactIntegrityConfigError(f"Unknown configuration key(s): {', '.join(sorted(unknown))}")

    enabled = _parse_env_bool(
        "PIPELINEGUARD_ARTIFACT_INTEGRITY_ENABLED",
        _parse_bool(data.get("enabled", False), "enabled"),
    )

    cosign_raw = data.get("cosign", {})
    if not isinstance(cosign_raw, Mapping):
        raise ArtifactIntegrityConfigError("Field 'cosign' must be a mapping")
    c_mode = str(cosign_raw.get("mode", "keyless")).strip().lower()
    if c_mode not in {"keyless", "keyed"}:
        raise ArtifactIntegrityConfigError("cosign.mode must be 'keyless' or 'keyed'")
    c_bin = str(cosign_raw.get("binary_path", "cosign")).strip()
    if not c_bin:
        raise ArtifactIntegrityConfigError("cosign.binary_path must be non-empty")
    cosign_cfg = CosignConfig(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_COSIGN_ENABLED",
            _parse_bool(cosign_raw.get("enabled", False), "cosign.enabled"),
        ),
        binary_path=c_bin,
        mode=c_mode,
        key_ref=str(cosign_raw.get("key_ref", "")).strip(),
        oidc_issuer=_validate_https_url(str(cosign_raw.get("oidc_issuer", "")), "cosign.oidc_issuer"),
        expected_identity=str(cosign_raw.get("expected_identity", "")).strip(),
        rekor_url=_validate_https_url(str(cosign_raw.get("rekor_url", "")), "cosign.rekor_url"),
        timeout_seconds=_parse_timeout(cosign_raw.get("timeout_seconds"), "cosign.timeout_seconds"),
    )

    ed_raw = data.get("ed25519", {})
    if not isinstance(ed_raw, Mapping):
        raise ArtifactIntegrityConfigError("Field 'ed25519' must be a mapping")
    priv_env = str(ed_raw.get("private_key_env_var", "")).strip()
    pub_env = str(ed_raw.get("public_key_env_var", "")).strip()
    if priv_env and not _ENV_NAME_RE.fullmatch(priv_env):
        raise ArtifactIntegrityConfigError("ed25519.private_key_env_var must be an uppercase env var name")
    if pub_env and not _ENV_NAME_RE.fullmatch(pub_env):
        raise ArtifactIntegrityConfigError("ed25519.public_key_env_var must be an uppercase env var name")
    ed_cfg = Ed25519Config(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_ED25519_ENABLED",
            _parse_bool(ed_raw.get("enabled", False), "ed25519.enabled"),
        ),
        private_key_path=str(ed_raw.get("private_key_path", "")).strip(),
        public_key_path=str(ed_raw.get("public_key_path", "")).strip(),
        private_key_env_var=priv_env,
        public_key_env_var=pub_env,
        enforce_posix_permissions=_parse_bool(
            ed_raw.get("enforce_posix_permissions", True), "ed25519.enforce_posix_permissions"
        ),
    )

    prov_raw = data.get("provenance", {})
    if not isinstance(prov_raw, Mapping):
        raise ArtifactIntegrityConfigError("Field 'provenance' must be a mapping")
    min_alg = str(prov_raw.get("min_digest_algorithm", "sha256")).strip().lower()
    if min_alg not in _DIGEST_ALGS:
        raise ArtifactIntegrityConfigError("provenance.min_digest_algorithm must be sha256, sha384, or sha512")
    prov_cfg = ProvenancePolicyConfig(
        enabled=_parse_env_bool(
            "PIPELINEGUARD_PROVENANCE_ENABLED",
            _parse_bool(prov_raw.get("enabled", False), "provenance.enabled"),
        ),
        allowed_builders=_parse_str_tuple(prov_raw.get("allowed_builders"), "provenance.allowed_builders"),
        allowed_source_repos=_parse_str_tuple(
            prov_raw.get("allowed_source_repos"), "provenance.allowed_source_repos"
        ),
        allowed_refs=_parse_str_tuple(prov_raw.get("allowed_refs"), "provenance.allowed_refs"),
        min_digest_algorithm=min_alg,
        require_commit_sha=_parse_bool(prov_raw.get("require_commit_sha", True), "provenance.require_commit_sha"),
        required_slsa_level=_parse_int(
            prov_raw.get("required_slsa_level"),
            "provenance.required_slsa_level",
            minimum=0,
            maximum=3,
            default=1,
        ),
    )

    regs_raw = data.get("registries", {})
    if not isinstance(regs_raw, Mapping):
        raise ArtifactIntegrityConfigError("Field 'registries' must be a mapping")
    registries: dict[str, RegistryConfig] = {}
    for key, reg_raw in regs_raw.items():
        if not isinstance(key, str) or not isinstance(reg_raw, Mapping):
            raise ArtifactIntegrityConfigError(f"Registry config '{key}' must be a mapping")
        provider = str(reg_raw.get("provider", key)).strip().lower()
        if provider not in {"artifactory", "nexus", "codeartifact"}:
            raise ArtifactIntegrityConfigError(f"Unsupported registry provider: {provider!r}")
        allow_http = _parse_bool(reg_raw.get("allow_insecure_http", False), f"{key}.allow_insecure_http")
        tls_verify = _parse_bool(reg_raw.get("tls_verify", True), f"{key}.tls_verify")
        base_url = _validate_https_url(
            str(reg_raw.get("base_url", "")),
            f"{key}.base_url",
            allow_insecure_http=allow_http,
        )
        tok_env = str(reg_raw.get("token_env_var", "")).strip()
        if tok_env and not _ENV_NAME_RE.fullmatch(tok_env):
            raise ArtifactIntegrityConfigError(f"{key}.token_env_var must be an uppercase env var name")
        registries[key] = RegistryConfig(
            enabled=_parse_bool(reg_raw.get("enabled", False), f"{key}.enabled"),
            provider=provider,
            base_url=base_url,
            repository_name=str(reg_raw.get("repository_name", "")).strip(),
            domain_name=str(reg_raw.get("domain_name", "")).strip(),
            token_env_var=tok_env,
            timeout_seconds=_parse_timeout(reg_raw.get("timeout_seconds"), f"{key}.timeout_seconds"),
            max_artifact_bytes=_parse_int(
                reg_raw.get("max_artifact_bytes"),
                f"{key}.max_artifact_bytes",
                minimum=1,
                maximum=5 * 1024 * 1024 * 1024,
                default=104_857_600,
            ),
            tls_verify=tls_verify,
            enforce_immutability=_parse_bool(
                reg_raw.get("enforce_immutability", True), f"{key}.enforce_immutability"
            ),
            allow_insecure_http=allow_http,
        )

    return ArtifactIntegrityConfig(
        enabled=enabled,
        cosign=cosign_cfg,
        ed25519=ed_cfg,
        provenance=prov_cfg,
        registries=registries,
    )


def load_integrity_config_file(path: str | Path) -> ArtifactIntegrityConfig:
    """Safely load artifact integrity YAML config (rejecting symlinks and oversized files)."""
    target = Path(path)
    if target.is_symlink() or not target.is_file():
        raise ArtifactIntegrityConfigError("Config path must point to a regular non-symlink file")
    raw = target.read_bytes()
    if len(raw) > _MAX_POLICY_BYTES:
        raise ArtifactIntegrityConfigError("Config file exceeds maximum allowed size")
    try:
        parsed = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ArtifactIntegrityConfigError("Config file contains invalid YAML") from exc
    if not isinstance(parsed, Mapping):
        raise ArtifactIntegrityConfigError("Config root document must be a YAML mapping")
    return validate_integrity_config(parsed)
