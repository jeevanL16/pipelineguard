"""Tests for Phase F configuration loading, validation, and rule registry."""

from __future__ import annotations

from pathlib import Path

import pytest

from security.ci import (
    PLATFORM_REGISTRY,
    CiConfigError,
    PhaseFConfig,
    load_ci_config_file,
    lookup_any_rule,
    validate_ci_config,
)
from security.ci.rules import PlatformRule
from security.workflow.rules import Action, Severity


def test_example_policy_loads_with_all_features_off() -> None:
    policy_path = Path(__file__).resolve().parents[1] / "ci_policy.example.yml"
    cfg = load_ci_config_file(policy_path)
    assert cfg.dry_run is True
    assert cfg.adapters.enabled is False
    assert cfg.telemetry.enabled is False
    assert cfg.vetting.enabled is False
    assert cfg.vetting.osv_enabled is False
    assert cfg.vetting.offline_only is True


def test_config_rejects_malformed_and_insecure_values(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.yml"
    with pytest.raises(CiConfigError, match="Cannot read"):
        load_ci_config_file(missing)

    non_mapping = tmp_path / "list.yml"
    non_mapping.write_text("- item1\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="mapping"):
        load_ci_config_file(non_mapping)

    bad_url = tmp_path / "http_osv.yml"
    bad_url.write_text(
        "vetting:\n  enabled: true\n  osv_enabled: true\n  offline_only: false\n"
        "  osv_api_url: http://insecure.example.com/v1\n",
        encoding="utf-8",
    )
    with pytest.raises(CiConfigError, match="HTTPS"):
        load_ci_config_file(bad_url)

    bad_platform = tmp_path / "platform.yml"
    bad_platform.write_text("adapters:\n  platforms:\n    - travis\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="Unsupported adapter platforms"):
        load_ci_config_file(bad_platform)

    bad_bool = tmp_path / "bool.yml"
    bad_bool.write_text('dry_run: "yes"\n', encoding="utf-8")
    with pytest.raises(CiConfigError, match="boolean"):
        load_ci_config_file(bad_bool)

    bad_int = tmp_path / "int.yml"
    bad_int.write_text("adapters:\n  max_nodes: 2\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="integer"):
        load_ci_config_file(bad_int)

    bad_float = tmp_path / "float.yml"
    bad_float.write_text("telemetry:\n  duration_multiplier_threshold: 0.5\n", encoding="utf-8")
    with pytest.raises(CiConfigError):
        load_ci_config_file(bad_float)

    bad_list = tmp_path / "badlist.yml"
    bad_list.write_text("telemetry:\n  allowed_commands: pytest\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="list of strings"):
        load_ci_config_file(bad_list)

    oversized = tmp_path / "big.yml"
    oversized.write_text("dry_run: true\n# " + ("x" * 270_000), encoding="utf-8")
    with pytest.raises(CiConfigError, match="max size"):
        load_ci_config_file(oversized)


def test_validate_ci_config_empty_env_rejected() -> None:
    from security.ci.config import TelemetryConfig

    with pytest.raises(CiConfigError, match="webhook_secret_env"):
        validate_ci_config(PhaseFConfig(telemetry=TelemetryConfig(webhook_secret_env="  ")))


def test_rule_lookup_covers_workflow_and_phase_f_rules() -> None:
    wf_rule = lookup_any_rule("PG-WF-001")
    assert wf_rule.id == "PG-WF-001"
    for prefix in ("PG-GL-001", "PG-JK-001", "PG-CC-001", "PG-TK-001", "PG-TL-001", "PG-DV-001"):
        r = lookup_any_rule(prefix)
        assert r.id == prefix
    assert len(PLATFORM_REGISTRY) >= 28

    with pytest.raises(KeyError):
        lookup_any_rule("PG-XX-999")

    with pytest.raises(ValueError, match="Invalid Phase F rule ID"):
        PlatformRule(
            id="PG-WF-001",
            title="t",
            description="d",
            severity=Severity.LOW,
            action=Action.WARN,
            cwe="CWE-20",
            remediation="r",
        )
