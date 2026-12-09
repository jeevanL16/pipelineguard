"""Configuration models and strict policy loader for Phase F (security/ci)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

SUPPORTED_PLATFORMS: frozenset[str] = frozenset({"gitlab", "jenkins", "circleci", "tekton"})
MAX_POLICY_FILE_BYTES: int = 262_144


class CiConfigError(ValueError):
    """Raised when Phase F policy configuration is invalid (fail-closed)."""


class CiFeatureDisabledError(RuntimeError):
    """Raised when an explicitly disabled Phase F capability is directly invoked."""


def _validate_https_url(url: str, *, field_name: str, allow_empty: bool) -> str:
    stripped = url.strip()
    if not stripped:
        if allow_empty:
            return ""
        raise CiConfigError(f"{field_name} must not be empty when feature is enabled")
    parsed = urlparse(stripped)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise CiConfigError(f"{field_name} must be an HTTPS URL with a valid host")
    return stripped.rstrip("/")


def _require_bool(mapping: dict[str, Any], key: str, default: bool) -> bool:
    if key not in mapping:
        return default
    val = mapping[key]
    if not isinstance(val, bool):
        raise CiConfigError(f"Configuration key '{key}' must be a boolean")
    return val


def _require_int(mapping: dict[str, Any], key: str, default: int, *, minimum: int) -> int:
    if key not in mapping:
        return default
    val = mapping[key]
    if isinstance(val, bool) or not isinstance(val, int) or val < minimum:
        raise CiConfigError(f"Configuration key '{key}' must be an integer >= {minimum}")
    return val


def _require_float(mapping: dict[str, Any], key: str, default: float, *, minimum: float) -> float:
    if key not in mapping:
        return default
    val = mapping[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)) or float(val) < minimum:
        raise CiConfigError(f"Configuration key '{key}' must be a number >= {minimum}")
    return float(val)


def _require_str_tuple(
    mapping: dict[str, Any],
    key: str,
    default: tuple[str, ...],
) -> tuple[str, ...]:
    if key not in mapping or mapping[key] is None:
        return default
    raw = mapping[key]
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise CiConfigError(f"Configuration key '{key}' must be a list of strings")
    return tuple(item.strip() for item in raw if item.strip())


@dataclass(frozen=True)
class CiAdaptersConfig:
    """Settings for multi-platform CI adapters (OFF by default)."""

    enabled: bool = False
    max_file_bytes: int = 524_288
    max_nodes: int = 5000
    max_aliases: int = 50
    max_depth: int = 32
    flag_unsupported_constructs: bool = True
    platforms: tuple[str, ...] = ("gitlab", "jenkins", "circleci", "tekton")


@dataclass(frozen=True)
class TelemetryConfig:
    """Settings for runtime telemetry ingestion and anomaly rules (OFF by default)."""

    enabled: bool = False
    github_api_base_url: str = ""
    github_token_env: str = "GITHUB_TOKEN"
    webhook_secret_env: str = "PIPELINEGUARD_WEBHOOK_SECRET"
    webhook_replay_window_seconds: int = 300
    max_log_bytes: int = 2_097_152
    max_duration_seconds: float = 1800.0
    duration_multiplier_threshold: float = 2.5
    baseline_duration_seconds: float = 0.0
    max_cpu_percent: float = 95.0
    max_memory_mb: float = 4096.0
    redact_logs: bool = True
    request_timeout_seconds: float = 10.0
    allowed_outbound_hosts: tuple[str, ...] = ()
    allowed_commands: tuple[str, ...] = ()
    protected_file_patterns: tuple[str, ...] = (
        ".github/workflows/**",
        "*.tf",
        "package-lock.json",
        "requirements*.txt",
    )


@dataclass(frozen=True)
class DependencyVettingConfig:
    """Settings for CycloneDX SBOM, SHA policy, and OSV vetting (OFF by default)."""

    enabled: bool = False
    max_sbom_bytes: int = 2_097_152
    osv_enabled: bool = False
    osv_api_url: str = ""
    osv_timeout_seconds: float = 10.0
    osv_batch_size: int = 100
    offline_only: bool = True
    offline_cache_path: str = ""
    require_pinned_sha: bool = True
    allowed_unpinned_prefixes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PhaseFConfig:
    """Unified fail-closed configuration for Phase F modules."""

    dry_run: bool = True
    adapters: CiAdaptersConfig = field(default_factory=CiAdaptersConfig)
    telemetry: TelemetryConfig = field(default_factory=TelemetryConfig)
    vetting: DependencyVettingConfig = field(default_factory=DependencyVettingConfig)


def validate_ci_config(cfg: PhaseFConfig) -> PhaseFConfig:
    """Validate cross-field constraints on a PhaseFConfig; fail closed on errors."""
    unknown_platforms = set(cfg.adapters.platforms) - SUPPORTED_PLATFORMS
    if unknown_platforms:
        raise CiConfigError(f"Unsupported adapter platforms: {sorted(unknown_platforms)}")
    if cfg.adapters.max_file_bytes < 64 or cfg.adapters.max_nodes < 10:
        raise CiConfigError("Adapter limits max_file_bytes >= 64 and max_nodes >= 10 required")
    if cfg.adapters.max_aliases < 0 or cfg.adapters.max_depth < 4:
        raise CiConfigError("Adapter max_aliases >= 0 and max_depth >= 4 required")

    if cfg.telemetry.github_api_base_url:
        _validate_https_url(
            cfg.telemetry.github_api_base_url,
            field_name="telemetry.github_api_base_url",
            allow_empty=False,
        )
    if cfg.telemetry.webhook_replay_window_seconds < 1:
        raise CiConfigError("telemetry.webhook_replay_window_seconds must be >= 1")
    if cfg.telemetry.max_log_bytes < 64:
        raise CiConfigError("telemetry.max_log_bytes must be >= 64")
    if cfg.telemetry.max_duration_seconds <= 0 or cfg.telemetry.duration_multiplier_threshold <= 1.0:
        raise CiConfigError(
            "telemetry.max_duration_seconds > 0 and duration_multiplier_threshold > 1.0 required"
        )
    if not cfg.telemetry.webhook_secret_env.strip():
        raise CiConfigError("telemetry.webhook_secret_env must not be empty")

    if cfg.vetting.osv_enabled and not cfg.vetting.offline_only:
        _validate_https_url(
            cfg.vetting.osv_api_url,
            field_name="vetting.osv_api_url",
            allow_empty=False,
        )
    elif cfg.vetting.osv_api_url:
        _validate_https_url(
            cfg.vetting.osv_api_url,
            field_name="vetting.osv_api_url",
            allow_empty=False,
        )
    if cfg.vetting.max_sbom_bytes < 64 or cfg.vetting.osv_batch_size < 1:
        raise CiConfigError("vetting.max_sbom_bytes >= 64 and osv_batch_size >= 1 required")
    if cfg.vetting.osv_timeout_seconds <= 0:
        raise CiConfigError("vetting.osv_timeout_seconds must be > 0")
    return cfg


def load_ci_config_file(path: str | Path) -> PhaseFConfig:
    """Load and strictly validate a Phase F YAML configuration file."""
    cfg_path = Path(path)
    try:
        raw_bytes = cfg_path.read_bytes()
    except OSError as exc:
        raise CiConfigError(f"Cannot read CI policy config {cfg_path}: {exc}") from exc
    if len(raw_bytes) > MAX_POLICY_FILE_BYTES:
        raise CiConfigError(f"CI policy config exceeds max size ({MAX_POLICY_FILE_BYTES} bytes)")
    try:
        loaded = yaml.safe_load(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise CiConfigError(f"Invalid YAML in CI policy config: {exc}") from exc

    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise CiConfigError("Top-level CI policy config must be a YAML mapping")

    dry_run = _require_bool(loaded, "dry_run", True)
    adapters_raw = loaded.get("adapters", {})
    telemetry_raw = loaded.get("telemetry", {})
    vetting_raw = loaded.get("vetting", {})
    for sec_name, sec_val in (
        ("adapters", adapters_raw),
        ("telemetry", telemetry_raw),
        ("vetting", vetting_raw),
    ):
        if not isinstance(sec_val, dict):
            raise CiConfigError(f"Section '{sec_name}' must be a mapping")

    adapters = CiAdaptersConfig(
        enabled=_require_bool(adapters_raw, "enabled", False),
        max_file_bytes=_require_int(adapters_raw, "max_file_bytes", 524_288, minimum=64),
        max_nodes=_require_int(adapters_raw, "max_nodes", 5000, minimum=10),
        max_aliases=_require_int(adapters_raw, "max_aliases", 50, minimum=0),
        max_depth=_require_int(adapters_raw, "max_depth", 32, minimum=4),
        flag_unsupported_constructs=_require_bool(
            adapters_raw, "flag_unsupported_constructs", True
        ),
        platforms=_require_str_tuple(
            adapters_raw, "platforms", ("gitlab", "jenkins", "circleci", "tekton")
        ),
    )

    gh_url = telemetry_raw.get("github_api_base_url", "")
    if not isinstance(gh_url, str):
        raise CiConfigError("telemetry.github_api_base_url must be a string")
    gh_env = telemetry_raw.get("github_token_env", "GITHUB_TOKEN")
    wh_env = telemetry_raw.get("webhook_secret_env", "PIPELINEGUARD_WEBHOOK_SECRET")
    if not isinstance(gh_env, str) or not isinstance(wh_env, str):
        raise CiConfigError("telemetry token/webhook env var names must be strings")

    telemetry = TelemetryConfig(
        enabled=_require_bool(telemetry_raw, "enabled", False),
        github_api_base_url=gh_url.strip(),
        github_token_env=gh_env.strip(),
        webhook_secret_env=wh_env.strip(),
        webhook_replay_window_seconds=_require_int(
            telemetry_raw, "webhook_replay_window_seconds", 300, minimum=1
        ),
        max_log_bytes=_require_int(telemetry_raw, "max_log_bytes", 2_097_152, minimum=64),
        max_duration_seconds=_require_float(
            telemetry_raw, "max_duration_seconds", 1800.0, minimum=0.1
        ),
        duration_multiplier_threshold=_require_float(
            telemetry_raw, "duration_multiplier_threshold", 2.5, minimum=1.01
        ),
        baseline_duration_seconds=_require_float(
            telemetry_raw, "baseline_duration_seconds", 0.0, minimum=0.0
        ),
        max_cpu_percent=_require_float(telemetry_raw, "max_cpu_percent", 95.0, minimum=1.0),
        max_memory_mb=_require_float(telemetry_raw, "max_memory_mb", 4096.0, minimum=1.0),
        redact_logs=_require_bool(telemetry_raw, "redact_logs", True),
        request_timeout_seconds=_require_float(
            telemetry_raw, "request_timeout_seconds", 10.0, minimum=0.1
        ),
        allowed_outbound_hosts=_require_str_tuple(telemetry_raw, "allowed_outbound_hosts", ()),
        allowed_commands=_require_str_tuple(telemetry_raw, "allowed_commands", ()),
        protected_file_patterns=_require_str_tuple(
            telemetry_raw,
            "protected_file_patterns",
            (".github/workflows/**", "*.tf", "package-lock.json", "requirements*.txt"),
        ),
    )

    osv_url = vetting_raw.get("osv_api_url", "")
    cache_path = vetting_raw.get("offline_cache_path", "")
    if not isinstance(osv_url, str) or not isinstance(cache_path, str):
        raise CiConfigError("vetting.osv_api_url and offline_cache_path must be strings")

    vetting = DependencyVettingConfig(
        enabled=_require_bool(vetting_raw, "enabled", False),
        max_sbom_bytes=_require_int(vetting_raw, "max_sbom_bytes", 2_097_152, minimum=64),
        osv_enabled=_require_bool(vetting_raw, "osv_enabled", False),
        osv_api_url=osv_url.strip(),
        osv_timeout_seconds=_require_float(
            vetting_raw, "osv_timeout_seconds", 10.0, minimum=0.1
        ),
        osv_batch_size=_require_int(vetting_raw, "osv_batch_size", 100, minimum=1),
        offline_only=_require_bool(vetting_raw, "offline_only", True),
        offline_cache_path=cache_path.strip(),
        require_pinned_sha=_require_bool(vetting_raw, "require_pinned_sha", True),
        allowed_unpinned_prefixes=_require_str_tuple(
            vetting_raw, "allowed_unpinned_prefixes", ()
        ),
    )

    return validate_ci_config(
        PhaseFConfig(dry_run=dry_run, adapters=adapters, telemetry=telemetry, vetting=vetting)
    )
