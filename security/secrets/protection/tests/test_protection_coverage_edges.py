"""Focused edge-case coverage tests for E1-E4 secrets protection config, scanner, backends, and rotation."""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any

import httpx
import pytest

from security.secrets.protection.backends import (
    AwsSecretsManagerBackend,
    AzureKeyVaultBackend,
    VaultSecretsBackend,
)
from security.secrets.protection.config import (
    AwsSecretsBackendConfig,
    AzureKeyVaultBackendConfig,
    LogScannerConfig,
    SecretsProtectionConfigError,
    VaultBackendConfig,
    load_secrets_config_file,
    validate_secrets_config,
)
from security.secrets.protection.log_scanner import LogEnvScanner
from security.secrets.protection.redact import redact_secret_text, resolve_fingerprint_salt
from security.secrets.protection.rotation import (
    RotationOrchestrator,
    RotationOutcome,
    RotationRequest,
)


def test_secrets_config_invalid_fields_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"bad_top_key": 1})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"enabled": "yes"})

    monkeypatch.setenv("PIPELINEGUARD_SECRETS_PROTECTION_ENABLED", "maybe")
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({})
    monkeypatch.delenv("PIPELINEGUARD_SECRETS_PROTECTION_ENABLED", raising=False)

    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"scanner": {"preview_mode": "raw"}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"scanner": {"fingerprint_salt_env_var": "bad_lower"}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"scanner": {"allowlist_regexes": ["[broken"]}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"scanner": {"max_line_length": 5}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"scanner": {"entropy_threshold": 99.0}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"backends": {"vault": {"address": "http://vault.test"}}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"backends": {"vault": {"address": "https://u:p@vault.test"}}})
    with pytest.raises(SecretsProtectionConfigError):
        validate_secrets_config({"backends": {"vault": {"token_env_var": "bad_tok"}}})

    bad_file = tmp_path / "bad.yml"
    bad_file.write_text("- not a mapping\n", encoding="utf-8")
    with pytest.raises(SecretsProtectionConfigError):
        load_secrets_config_file(bad_file)


def test_scanner_stdin_masked_preview_allowlist_and_salt_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pat = "ghp_" + ("MnOpQrStUvWx" * 3)
    monkeypatch.setenv("PG_FP_SALT", "unit-test-salt")
    assert resolve_fingerprint_salt("PG_FP_SALT") == b"unit-test-salt"

    cfg = LogScannerConfig(
        enabled=True,
        preview_mode="masked",
        fingerprint_salt_env_var="PG_FP_SALT",
        allowlist_paths=("ignored/",),
        allowlist_regexes=("^ghp_ALLOWLIST",),
    )
    scanner = LogEnvScanner(cfg)
    assert scanner.scan_stream(["TOKEN=" + pat], source_name="ignored/build.log") == []

    monkeypatch.setattr("sys.stdin", io.StringIO(f"TOKEN={pat}\nTOKEN=ghp_ALLOWLIST{'1' * 20}\n"))
    found = scanner.scan_stdin()
    assert len(found) >= 1
    assert {f.line for f in found} == {1}
    assert found[0].preview != "[REDACTED]"
    assert "*" in found[0].preview
    assert pat not in found[0].preview


def test_vault_token_file_errors_and_aws_azure_exception_branches(tmp_path: Path) -> None:
    tok_file = tmp_path / "vault.tok"
    tok_file.write_text("hvs.filetok123456\n", encoding="utf-8")

    cfg = VaultBackendConfig(
        enabled=True,
        address="https://vault.example.internal",
        token_file_path=str(tok_file),
        namespace="team-a",
        kv_version=1,
        max_retries=0,
    )

    def err_transport(request: httpx.Request) -> httpx.Response:
        if request.headers.get("X-Vault-Namespace") == "team-a" and request.method == "POST":
            return httpx.Response(500)
        return httpx.Response(403)

    vault = VaultSecretsBackend(cfg, transport=httpx.MockTransport(err_transport))
    assert vault.read_metadata("ci/app").ok is False
    assert vault.rotate("ci/app", dry_run=False).ok is False
    assert vault.revoke("ci/app", dry_run=False).ok is False

    # AWS / Azure client raising runtime exceptions handled without leaking secrets
    class _BrokenClient:
        def describe_secret(self, **_kw: Any) -> Any:
            raise RuntimeError("aws boom")

        def rotate_secret(self, **_kw: Any) -> Any:
            raise RuntimeError("aws rotate boom")

        def delete_secret(self, **_kw: Any) -> Any:
            raise RuntimeError("aws delete boom")

        def get_secret_properties(self, *_a: Any) -> Any:
            raise RuntimeError("az props boom")

        def set_secret(self, *_a: Any) -> Any:
            raise RuntimeError("az set boom")

        def update_secret_properties(self, *_a: Any, **_kw: Any) -> Any:
            raise RuntimeError("az revoke boom")

    aws = AwsSecretsManagerBackend(AwsSecretsBackendConfig(enabled=True), client=_BrokenClient())
    assert aws.read_metadata("x").ok is False
    assert aws.rotate("x", dry_run=False).ok is False
    assert aws.revoke("x", dry_run=False).ok is False

    az = AzureKeyVaultBackend(
        AzureKeyVaultBackendConfig(enabled=True, vault_url="https://kv.vault.azure.net"),
        client=_BrokenClient(),
    )
    assert az.read_metadata("x").ok is False
    assert az.rotate("x", dry_run=False).ok is False
    assert az.revoke("x", dry_run=False).ok is False


def test_rotation_cooldown_rate_limit_disabled_and_exception_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_EDGE_VTOK", "hvs.edgetok123456")
    now = 100.0

    class _ExplodingBackend(VaultSecretsBackend):
        def rotate(self, secret_ref: str, *, new_value: str | None = None, dry_run: bool = True) -> Any:
            raise RuntimeError("backend crash")

        def revoke(self, secret_ref: str, *, dry_run: bool = True) -> Any:
            raise RuntimeError("revoke crash")

    disabled_cfg = validate_secrets_config({"rotation": {"enabled": False}})
    backend = VaultSecretsBackend(
        VaultBackendConfig(enabled=True, address="https://vault.example.internal", token_env_var="PG_EDGE_VTOK")
    )
    orch_off = RotationOrchestrator(disabled_cfg, backend, notify_slack=False)
    req = RotationRequest(
        event_id="E-1",
        secret_ref="ci/key1",
        rule_id="github-pat",
        severity="HIGH",
        fingerprint="11" * 32,
    )
    assert orch_off.handle_leak(req).outcome == RotationOutcome.SKIPPED_DISABLED

    cfg = validate_secrets_config(
        {
            "enabled": True,
            "dry_run": False,
            "backends": {"vault": {"enabled": True, "address": "https://vault.example.internal", "token_env_var": "PG_EDGE_VTOK"}},
            "rotation": {
                "enabled": True,
                "dry_run": False,
                "cooldown_seconds": 60,
                "rate_limit_max_actions": 1,
                "rate_limit_window_seconds": 300,
                "allowed_secret_targets": ["ci/*"],
            },
        }
    )

    exploding = RotationOrchestrator(cfg, _ExplodingBackend(cfg.vault), clock=lambda: now, notify_slack=False)
    fail_res = exploding.handle_leak(req)
    assert fail_res.outcome == RotationOutcome.FAILED and "backend crash" in fail_res.message

    # Clean transport to test cooldown + window rate limit cleanly
    ok_backend = VaultSecretsBackend(
        cfg.vault,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": {"version": 1}})),
    )
    orch = RotationOrchestrator(cfg, ok_backend, clock=lambda: now, notify_slack=False)
    assert orch.handle_leak(req).outcome == RotationOutcome.EXECUTED

    req_same_target = RotationRequest(
        event_id="E-2",
        secret_ref="ci/key1",
        rule_id="github-pat",
        severity="HIGH",
        fingerprint="22" * 32,
    )
    assert orch.handle_leak(req_same_target).outcome == RotationOutcome.SKIPPED_COOLDOWN

    now += 70.0
    req_other_target = RotationRequest(
        event_id="E-3",
        secret_ref="ci/key2",
        rule_id="github-pat",
        severity="HIGH",
        fingerprint="33" * 32,
    )
    assert orch.handle_leak(req_other_target).outcome == RotationOutcome.SKIPPED_RATE_LIMIT
    assert os.getenv("PG_EDGE_VTOK")


def test_redact_quoted_multiword_and_multiline_pem_idempotent() -> None:
    assert redact_secret_text('password="my secret phrase"') == "password=[REDACTED]"
    assert redact_secret_text('token="example token with spaces"') == "token=[REDACTED]"
    assert redact_secret_text("password='my secret phrase'") == "password=[REDACTED]"
    assert redact_secret_text("token='example token with spaces'") == "token=[REDACTED]"

    ordinary = "Workflow status: token policy reviewed; password check passed."
    assert redact_secret_text(ordinary) == ordinary

    for pem_label in ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "OPENSSH PRIVATE KEY"):
        pem_block = (
            f"header-context\n"
            f"-----BEGIN {pem_label}-----\n"
            f"Proc-Type: 4,ENCRYPTED\n"
            f"SYNTHETIC_PEM_BODY_LINE_12345\n"
            f"-----END {pem_label}-----\n"
            f"footer-context"
        )
        once = redact_secret_text(pem_block)
        twice = redact_secret_text(once)
        assert once == "header-context\n[REDACTED]\nfooter-context"
        assert twice == once
        assert "BEGIN" not in once
        assert "END" not in once
        assert "SYNTHETIC_PEM_BODY_LINE_12345" not in once

    for pem_label in ("PRIVATE KEY", "RSA PRIVATE KEY", "OPENSSH PRIVATE KEY"):
        incomplete = (
            f"Error: -----BEGIN {pem_label}-----\n"
            f"INCOMPLETE_PRIVATE_BODY_12345\n"
            f"More private data"
        )
        once_inc = redact_secret_text(incomplete)
        twice_inc = redact_secret_text(once_inc)
        assert once_inc == "Error: [REDACTED]"
        assert twice_inc == once_inc
        assert "INCOMPLETE_PRIVATE_BODY_12345" not in once_inc
        assert "More private data" not in once_inc

    # Incomplete PEM block stops at an independent subsequent BEGIN marker
    mixed_pem = (
        "Error: -----BEGIN PRIVATE KEY-----\nINCOMPLETE_BODY\n"
        "-----BEGIN CERTIFICATE-----\nCERT_DATA\n-----END CERTIFICATE-----"
    )
    once_mixed = redact_secret_text(mixed_pem)
    assert once_mixed == (
        "Error: [REDACTED]-----BEGIN CERTIFICATE-----\nCERT_DATA\n-----END CERTIFICATE-----"
    )
    assert redact_secret_text(once_mixed) == once_mixed
