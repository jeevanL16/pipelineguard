"""SecretsBackend interface and adapters for HashiCorp Vault, AWS Secrets Manager, and Azure Key Vault."""

from __future__ import annotations

import importlib
import os
import re
import secrets
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from security.secrets.protection.config import (
    AwsSecretsBackendConfig,
    AzureKeyVaultBackendConfig,
    VaultBackendConfig,
)
from security.secrets.protection.redact import redact_secret_text

_REF_SEG_RE = re.compile(r"^[A-Za-z0-9._:@/-]{1,512}$")


class SecretsBackendDependencyError(ImportError):
    """Raised when an optional cloud SDK (boto3 or azure-*) is not installed."""


@dataclass(frozen=True)
class SecretMetadata:
    """Non-secret metadata descriptor returned by SecretsBackend (never holds secret values)."""

    secret_ref: str
    version: str | None = None
    enabled: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BackendOperationResult:
    """Result returned by read_metadata, rotate, or revoke on a SecretsBackend."""

    ok: bool
    backend: str
    operation: str
    secret_ref: str
    dry_run: bool
    http_status: int | None = None
    metadata: SecretMetadata | None = None
    message: str = ""


def _validate_secret_ref(secret_ref: str) -> str:
    cleaned = secret_ref.strip()
    if (
        not cleaned
        or ".." in cleaned
        or "\\" in cleaned
        or "?" in cleaned
        or "#" in cleaned
        or any(ch.isspace() for ch in cleaned)
        or not _REF_SEG_RE.fullmatch(cleaned)
    ):
        raise ValueError("secret_ref contains invalid characters or traversal segments")
    return cleaned


class SecretsBackend(ABC):
    """Abstract interface for external secret management backends."""

    backend_name: str

    @abstractmethod
    def read_metadata(self, secret_ref: str) -> BackendOperationResult:
        """Inspect non-secret metadata for secret_ref (must never return secret values)."""

    @abstractmethod
    def rotate(
        self,
        secret_ref: str,
        *,
        new_value: str | None = None,
        dry_run: bool = True,
    ) -> BackendOperationResult:
        """Rotate or publish a new version of secret_ref (dry-run by default)."""

    @abstractmethod
    def revoke(self, secret_ref: str, *, dry_run: bool = True) -> BackendOperationResult:
        """Revoke, disable, or soft-delete secret_ref where supported by the provider."""


class VaultSecretsBackend(SecretsBackend):
    """HashiCorp Vault HTTP REST adapter (KV v1/v2 metadata, version rotation, lease/version revoke).

    API boundary note: Vault KV stores arbitrary bytes and cannot unilaterally invalidate
    upstream third-party SaaS credentials (e.g. GitHub PATs) unless backed by a dynamic
    secrets engine (where `lease:<id>` revokes via `/v1/sys/leases/revoke`).
    """

    backend_name = "hashicorp-vault"

    def __init__(
        self,
        config: VaultBackendConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport

    def _read_token(self) -> str:
        if self._config.token_env_var:
            val = os.getenv(self._config.token_env_var, "").strip()
            if val:
                return val
        if self._config.token_file_path:
            tok_path = Path(self._config.token_file_path)
            if tok_path.is_symlink() or not tok_path.is_file():
                raise ValueError("Vault token_file_path must point to a regular non-symlink file")
            val = tok_path.read_text(encoding="utf-8").strip()
            if val:
                return val
        raise ValueError("Vault token is missing (configure token_env_var or token_file_path)")

    def _build_client(self, token: str) -> httpx.Client:
        if not self._config.enabled:
            raise ValueError("HashiCorp Vault backend is disabled in config")
        if not self._config.address:
            raise ValueError("HashiCorp Vault address must be configured")
        headers = {
            "X-Vault-Token": token,
            "Accept": "application/json",
            "User-Agent": "PipelineGuard-Vault/1.0",
        }
        if self._config.namespace:
            headers["X-Vault-Namespace"] = self._config.namespace
        return httpx.Client(
            base_url=self._config.address,
            headers=headers,
            timeout=self._config.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            verify=self._config.tls_verify,
            transport=self._transport,
        )

    def _request_with_retry(
        self,
        method: str,
        path: str,
        *,
        token: str,
        json_body: dict[str, Any] | None = None,
        extra_secrets: Iterable[str] = (),
    ) -> httpx.Response:
        attempts = max(1, self._config.max_retries + 1)
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                with self._build_client(token) as client:
                    resp = client.request(method, path, json=json_body)
                if resp.status_code in {429, 502, 503, 504} and attempt < attempts - 1:
                    continue
                return resp
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < attempts - 1:
                    continue
                raise
            except httpx.HTTPError as exc:
                raise ValueError(redact_secret_text(f"Vault transport error: {type(exc).__name__}", (token, *extra_secrets))) from exc
        if last_exc is not None:
            raise last_exc
        raise ValueError("Vault request exceeded retry budget")

    def _encode_vault_path(self, secret_ref: str) -> str:
        ref = _validate_secret_ref(secret_ref).lstrip("/")
        return "/".join(quote(seg, safe="") for seg in ref.split("/") if seg)

    def read_metadata(self, secret_ref: str) -> BackendOperationResult:
        auth_val: str | None = None
        try:
            ref = _validate_secret_ref(secret_ref)
            encoded = self._encode_vault_path(ref)
            auth_val = self._read_token()
            mount = quote(self._config.mount_path, safe="")
            path = f"/v1/{mount}/metadata/{encoded}" if self._config.kv_version == 2 else f"/v1/{mount}/{encoded}"
            resp = self._request_with_retry("GET", path, token=auth_val)
        except httpx.TimeoutException:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="read_metadata",
                secret_ref=secret_ref,
                dry_run=False,
                message="Vault metadata request timed out",
            )
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="read_metadata",
                secret_ref=secret_ref,
                dry_run=False,
                message=redact_secret_text(str(exc), (auth_val,) if auth_val else ()),
            )

        if resp.status_code != 200:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="read_metadata",
                secret_ref=secret_ref,
                dry_run=False,
                http_status=resp.status_code,
                message=f"Vault metadata failed with HTTP {resp.status_code}",
            )

        body = resp.json()
        data = body.get("data") if isinstance(body, dict) else {}
        if not isinstance(data, dict):
            data = {}
        version = str(data.get("current_version")) if data.get("current_version") is not None else None
        meta = SecretMetadata(
            secret_ref=ref,
            version=version,
            created_at=str(data.get("created_time")) if data.get("created_time") else None,
            updated_at=str(data.get("updated_time")) if data.get("updated_time") else None,
            details={"kv_version": self._config.kv_version},
        )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="read_metadata",
            secret_ref=ref,
            dry_run=False,
            http_status=200,
            metadata=meta,
            message="Vault secret metadata retrieved",
        )

    def rotate(
        self,
        secret_ref: str,
        *,
        new_value: str | None = None,
        dry_run: bool = True,
    ) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
            encoded = self._encode_vault_path(ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )

        mount = quote(self._config.mount_path, safe="")
        path = f"/v1/{mount}/data/{encoded}" if self._config.kv_version == 2 else f"/v1/{mount}/{encoded}"
        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would POST {path} to write rotated secret version",
            )

        auth_val: str | None = None
        secret_val = new_value or secrets.token_urlsafe(32)
        payload = {"data": {"value": secret_val}} if self._config.kv_version == 2 else {"value": secret_val}
        try:
            auth_val = self._read_token()
            resp = self._request_with_retry(
                "POST",
                path,
                token=auth_val,
                json_body=payload,
                extra_secrets=(secret_val,),
            )
        except httpx.TimeoutException:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=False,
                message="Vault rotate request timed out",
            )
        except ValueError as exc:
            extras = (auth_val, secret_val) if auth_val else (secret_val,)
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc), extras),
            )

        if resp.status_code not in {200, 204}:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=False,
                http_status=resp.status_code,
                message=f"Vault rotate failed with HTTP {resp.status_code}",
            )
        ver = None
        if resp.content:
            parsed = resp.json()
            data = parsed.get("data") if isinstance(parsed, dict) else {}
            if isinstance(data, dict) and data.get("version") is not None:
                ver = str(data.get("version"))
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="rotate",
            secret_ref=ref,
            dry_run=False,
            http_status=resp.status_code,
            metadata=SecretMetadata(secret_ref=ref, version=ver),
            message="Vault secret rotated cleanly",
        )

    def revoke(self, secret_ref: str, *, dry_run: bool = True) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )

        is_lease = ref.startswith("lease:")
        mount = quote(self._config.mount_path, safe="")
        if is_lease:
            lease_id = ref.split(":", 1)[1]
            method = "PUT"
            path = "/v1/sys/leases/revoke"
            body: dict[str, Any] | None = {"lease_id": lease_id}
        else:
            encoded = self._encode_vault_path(ref)
            method = "DELETE"
            path = f"/v1/{mount}/data/{encoded}" if self._config.kv_version == 2 else f"/v1/{mount}/{encoded}"
            body = None

        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would {method} {path} to revoke Vault secret/lease",
            )

        auth_val: str | None = None
        try:
            auth_val = self._read_token()
            resp = self._request_with_retry(method, path, token=auth_val, json_body=body)
        except httpx.TimeoutException:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=False,
                message="Vault revoke request timed out",
            )
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc), (auth_val,) if auth_val else ()),
            )

        if resp.status_code not in {200, 204}:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=False,
                http_status=resp.status_code,
                message=f"Vault revoke failed with HTTP {resp.status_code}",
            )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="revoke",
            secret_ref=ref,
            dry_run=False,
            http_status=resp.status_code,
            message="Vault lease/secret revoked cleanly",
        )


class AwsSecretsManagerBackend(SecretsBackend):
    """AWS Secrets Manager adapter using lazy-imported boto3/botocore.

    API boundary note: AWS Secrets Manager triggers rotation via an attached Lambda
    (`rotate_secret`) and performs recoverable secret deletion (`delete_secret` with
    7-day recovery window); it cannot unilaterally invalidate third-party vendor tokens.
    """

    backend_name = "aws-secrets-manager"

    def __init__(self, config: AwsSecretsBackendConfig, *, client: Any | None = None) -> None:
        self._config = config
        self._injected_client = client

    def _client(self) -> Any:
        if not self._config.enabled:
            raise ValueError("AWS Secrets Manager backend is disabled in config")
        if self._injected_client is not None:
            return self._injected_client
        try:
            boto3 = importlib.import_module("boto3")
            botocore_config = importlib.import_module("botocore.config")
        except ImportError as exc:
            raise SecretsBackendDependencyError(
                "Optional dependency 'boto3' is required for AwsSecretsManagerBackend"
            ) from exc
        cfg = botocore_config.Config(
            region_name=self._config.region_name or None,
            connect_timeout=self._config.timeout_seconds,
            read_timeout=self._config.timeout_seconds,
            retries={"max_attempts": self._config.max_retries + 1, "mode": "standard"},
        )
        kwargs: dict[str, Any] = {"config": cfg}
        if self._config.endpoint_url:
            kwargs["endpoint_url"] = self._config.endpoint_url
        return boto3.client("secretsmanager", **kwargs)

    def read_metadata(self, secret_ref: str) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
            client = self._client()
            resp = client.describe_secret(SecretId=ref)
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="read_metadata",
                secret_ref=secret_ref,
                dry_run=False,
                message=redact_secret_text(str(exc)),
            )

        arn = str(resp.get("ARN", ref))
        changed = resp.get("LastChangedDate")
        meta = SecretMetadata(
            secret_ref=arn,
            enabled=resp.get("DeletedDate") is None,
            updated_at=str(changed) if changed else None,
            details={"rotation_enabled": bool(resp.get("RotationEnabled", False))},
        )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="read_metadata",
            secret_ref=arn,
            dry_run=False,
            metadata=meta,
            message="AWS Secrets Manager metadata retrieved",
        )

    def rotate(
        self,
        secret_ref: str,
        *,
        new_value: str | None = None,
        dry_run: bool = True,
    ) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )
        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would call AWS SecretsManager rotate_secret for {ref}",
            )
        try:
            client = self._client()
            resp = client.rotate_secret(SecretId=ref)
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc), (new_value,) if new_value else ()),
            )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="rotate",
            secret_ref=ref,
            dry_run=False,
            metadata=SecretMetadata(secret_ref=ref, version=str(resp.get("VersionId", "")) or None),
            message="AWS Secrets Manager rotation triggered",
        )

    def revoke(self, secret_ref: str, *, dry_run: bool = True) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )
        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would schedule recoverable delete_secret (7d) for {ref}",
            )
        try:
            client = self._client()
            client.delete_secret(SecretId=ref, RecoveryWindowInDays=7)
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc)),
            )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="revoke",
            secret_ref=ref,
            dry_run=False,
            message="AWS secret scheduled for recoverable deletion (7 days)",
        )


class AzureKeyVaultBackend(SecretsBackend):
    """Azure Key Vault Secrets adapter using lazy-imported azure.keyvault.secrets.

    API boundary note: Azure Key Vault disables secrets via `update_secret_properties(enabled=False)`
    and writes rotated versions via `set_secret`; Key Vault does not auto-generate arbitrary
    external credentials unless Key Vault Event Grid triggers a custom rotation function.
    """

    backend_name = "azure-key-vault"

    def __init__(self, config: AzureKeyVaultBackendConfig, *, client: Any | None = None) -> None:
        self._config = config
        self._injected_client = client

    def _client(self) -> Any:
        if not self._config.enabled:
            raise ValueError("Azure Key Vault backend is disabled in config")
        if not self._config.vault_url:
            raise ValueError("Azure Key Vault vault_url must be configured")
        if self._injected_client is not None:
            return self._injected_client
        try:
            kv_mod = importlib.import_module("azure.keyvault.secrets")
            az_id = importlib.import_module("azure.identity")
        except ImportError as exc:
            raise SecretsBackendDependencyError(
                "Optional dependencies 'azure-keyvault-secrets' and 'azure-identity' are required "
                "for AzureKeyVaultBackend"
            ) from exc
        credential = az_id.DefaultAzureCredential()
        return kv_mod.SecretClient(vault_url=self._config.vault_url, credential=credential)

    def read_metadata(self, secret_ref: str) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
            client = self._client()
            props = client.get_secret_properties(ref)
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="read_metadata",
                secret_ref=secret_ref,
                dry_run=False,
                message=redact_secret_text(str(exc)),
            )

        meta = SecretMetadata(
            secret_ref=ref,
            version=getattr(props, "version", None),
            enabled=getattr(props, "enabled", None),
            created_at=str(getattr(props, "created_on", "")) or None,
            updated_at=str(getattr(props, "updated_on", "")) or None,
        )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="read_metadata",
            secret_ref=ref,
            dry_run=False,
            metadata=meta,
            message="Azure Key Vault metadata retrieved",
        )

    def rotate(
        self,
        secret_ref: str,
        *,
        new_value: str | None = None,
        dry_run: bool = True,
    ) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )
        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would publish new Azure Key Vault secret version for {ref}",
            )
        secret_val = new_value or secrets.token_urlsafe(32)
        try:
            client = self._client()
            updated = client.set_secret(ref, secret_val)
            props = getattr(updated, "properties", None)
            ver = getattr(props, "version", None) if props is not None else None
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="rotate",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc), (secret_val,)),
            )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="rotate",
            secret_ref=ref,
            dry_run=False,
            metadata=SecretMetadata(secret_ref=ref, version=str(ver) if ver else None, enabled=True),
            message="Azure Key Vault secret version rotated",
        )

    def revoke(self, secret_ref: str, *, dry_run: bool = True) -> BackendOperationResult:
        try:
            ref = _validate_secret_ref(secret_ref)
        except ValueError as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=secret_ref,
                dry_run=dry_run,
                message=str(exc),
            )
        if dry_run:
            return BackendOperationResult(
                ok=True,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=True,
                message=f"[DRY-RUN] Would disable Azure Key Vault secret {ref}",
            )
        try:
            client = self._client()
            client.update_secret_properties(ref, enabled=False)
        except SecretsBackendDependencyError:
            raise
        except Exception as exc:
            return BackendOperationResult(
                ok=False,
                backend=self.backend_name,
                operation="revoke",
                secret_ref=ref,
                dry_run=False,
                message=redact_secret_text(str(exc)),
            )
        return BackendOperationResult(
            ok=True,
            backend=self.backend_name,
            operation="revoke",
            secret_ref=ref,
            dry_run=False,
            metadata=SecretMetadata(secret_ref=ref, enabled=False),
            message="Azure Key Vault secret disabled cleanly",
        )
