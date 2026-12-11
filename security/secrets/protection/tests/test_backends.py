"""Tests for E2/E4 Vault, AWS Secrets Manager, and Azure Key Vault adapters."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from security.secrets.protection.backends import (
    AwsSecretsManagerBackend,
    AzureKeyVaultBackend,
    SecretsBackendDependencyError,
    VaultSecretsBackend,
)
from security.secrets.protection.config import (
    AwsSecretsBackendConfig,
    AzureKeyVaultBackendConfig,
    VaultBackendConfig,
)


def _dummy_vault_token() -> str:
    return "hvs." + ("V4ultTestTok" * 2)


def test_vault_backend_dry_run_metadata_rotate_revoke_and_retries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []
    vtok = _dummy_vault_token()
    monkeypatch.setenv("PG_VAULT_TOK", vtok)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path == "/v1/secret/metadata/ci/api":
            return httpx.Response(
                200,
                json={"data": {"current_version": 3, "created_time": "2026-12-01T00:00:00Z", "data": {"secret": vtok}}},
            )
        if request.method == "POST" and request.url.path == "/v1/secret/data/ci/api":
            return httpx.Response(200, json={"data": {"version": 4}})
        if request.method == "DELETE" and request.url.path == "/v1/secret/data/ci/api":
            return httpx.Response(204)
        if request.method == "PUT" and request.url.path == "/v1/sys/leases/revoke":
            return httpx.Response(204)
        return httpx.Response(404)

    cfg = VaultBackendConfig(
        enabled=True,
        address="https://vault.example.internal:8200",
        mount_path="secret",
        kv_version=2,
        token_env_var="PG_VAULT_TOK",
        timeout_seconds=5.0,
        max_retries=2,
    )
    backend = VaultSecretsBackend(cfg, transport=httpx.MockTransport(handler))

    # Dry-run never hits the network
    assert backend.rotate("ci/api", dry_run=True).dry_run is True
    assert backend.revoke("ci/api", dry_run=True).dry_run is True
    assert calls == []

    # read_metadata returns version metadata ONLY and never returns secret values
    meta_res = backend.read_metadata("ci/api")
    assert meta_res.ok is True and meta_res.metadata is not None
    assert meta_res.metadata.version == "3"
    assert vtok not in str(meta_res)

    rot_res = backend.rotate("ci/api", dry_run=False)
    assert rot_res.ok is True and rot_res.metadata is not None and rot_res.metadata.version == "4"

    assert backend.revoke("ci/api", dry_run=False).ok is True
    assert backend.revoke("lease:db/creds/role/abc", dry_run=False).ok is True

    # Reject path traversal cleanly
    assert backend.read_metadata("../sys/auth").ok is False


@pytest.mark.parametrize("status_code", [401, 403, 404, 409, 429, 502])
def test_vault_http_errors_and_timeout_handled(
    status_code: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vtok = _dummy_vault_token()
    monkeypatch.setenv("PG_VAULT_TOK", vtok)
    attempt_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        return httpx.Response(status_code, text=f"denied token={vtok}")

    cfg = VaultBackendConfig(
        enabled=True,
        address="https://vault.example.internal",
        token_env_var="PG_VAULT_TOK",
        max_retries=1,
    )
    res = VaultSecretsBackend(cfg, transport=httpx.MockTransport(handler)).read_metadata("ci/key")
    assert res.ok is False and res.http_status == status_code
    assert vtok not in res.message
    if status_code in {429, 502}:
        assert attempt_count == 2
    else:
        assert attempt_count == 1

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    to_res = VaultSecretsBackend(cfg, transport=httpx.MockTransport(timeout_handler)).rotate("ci/key", dry_run=False)
    assert to_res.ok is False and "timed out" in to_res.message.lower()


def test_aws_and_azure_adapters_missing_sdks_and_mocked_clients() -> None:
    # 1. Missing SDK raises clear SecretsBackendDependencyError when no mock client injected
    aws_no_sdk = AwsSecretsManagerBackend(AwsSecretsBackendConfig(enabled=True, region_name="us-east-1"))
    az_no_sdk = AzureKeyVaultBackend(
        AzureKeyVaultBackendConfig(enabled=True, vault_url="https://kv.vault.azure.net")
    )
    with pytest.raises(SecretsBackendDependencyError, match="boto3"):
        aws_no_sdk.read_metadata("prod/db")
    with pytest.raises(SecretsBackendDependencyError, match="azure-keyvault-secrets"):
        az_no_sdk.read_metadata("db-pass")

    # 2. Mocked AWS client verifies metadata (no secret value), rotate, revoke, and dry-run
    class _FakeAwsClient:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def describe_secret(self, SecretId: str) -> dict[str, Any]:
            self.calls.append("describe")
            return {
                "ARN": f"arn:aws:secretsmanager:us-east-1:123:secret:{SecretId}",
                "LastChangedDate": datetime(2026, 12, 1, tzinfo=timezone.utc),
                "RotationEnabled": True,
            }

        def rotate_secret(self, SecretId: str) -> dict[str, Any]:
            self.calls.append("rotate")
            return {"VersionId": "v-new-1"}

        def delete_secret(self, SecretId: str, RecoveryWindowInDays: int = 7) -> dict[str, Any]:
            self.calls.append(f"delete:{RecoveryWindowInDays}")
            return {"ARN": SecretId}

    fake_aws = _FakeAwsClient()
    aws = AwsSecretsManagerBackend(AwsSecretsBackendConfig(enabled=True), client=fake_aws)
    assert aws.rotate("ci/key", dry_run=True).dry_run is True
    assert fake_aws.calls == []
    assert aws.read_metadata("ci/key").ok is True
    assert aws.rotate("ci/key", dry_run=False).ok is True
    assert aws.revoke("ci/key", dry_run=False).ok is True
    assert fake_aws.calls == ["describe", "rotate", "delete:7"]

    # 3. Mocked Azure Key Vault client
    class _FakeAzClient:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def get_secret_properties(self, name: str) -> object:
            self.calls.append("props")
            return SimpleNamespace(version="ver2", enabled=True, created_on="2026-12-01", updated_on="2026-12-02")

        def set_secret(self, name: str, value: str) -> object:
            self.calls.append("set")
            return SimpleNamespace(properties=SimpleNamespace(version="ver3"))

        def update_secret_properties(self, name: str, *, enabled: bool) -> None:
            self.calls.append(f"disable:{enabled}")

    fake_az = _FakeAzClient()
    az = AzureKeyVaultBackend(
        AzureKeyVaultBackendConfig(enabled=True, vault_url="https://kv.vault.azure.net"),
        client=fake_az,
    )
    assert az.rotate("my-secret", dry_run=True).dry_run is True
    assert fake_az.calls == []
    assert az.read_metadata("my-secret").ok is True
    assert az.rotate("my-secret", dry_run=False).ok is True
    assert az.revoke("my-secret", dry_run=False).ok is True
    assert fake_az.calls == ["props", "set", "disable:False"]


@pytest.mark.skipif(
    not os.getenv("PIPELINEGUARD_VAULT_DEV_ADDR"),
    reason="Optional Vault dev-container integration test requires Docker / PIPELINEGUARD_VAULT_DEV_ADDR",
)
def test_optional_vault_dev_container_integration() -> None:
    addr = os.environ["PIPELINEGUARD_VAULT_DEV_ADDR"]
    backend = VaultSecretsBackend(
        VaultBackendConfig(
            enabled=True,
            address=addr,
            token_env_var="PIPELINEGUARD_VAULT_DEV_TOKEN",
            allow_insecure_http=True,
        )
    )
    ref = "pipelineguard/smoke"
    rot1 = backend.rotate(ref, new_value="ci-ephemeral-secret-v1", dry_run=False)
    assert rot1.ok is True and rot1.backend == "hashicorp-vault"
    meta1 = backend.read_metadata(ref)
    assert meta1.ok is True and meta1.metadata is not None
    assert meta1.metadata.version == "1"
    rot2 = backend.rotate(ref, dry_run=False)
    assert rot2.ok is True
    meta2 = backend.read_metadata(ref)
    assert meta2.ok is True and meta2.metadata is not None
    assert meta2.metadata.version == "2"
    rev = backend.revoke(ref, dry_run=False)
    assert rev.ok is True
