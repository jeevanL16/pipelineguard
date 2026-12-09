"""Immutable artifact registry adapters for Artifactory, Nexus, and CodeArtifact."""

from __future__ import annotations

import hashlib
import hmac
import re
from pathlib import Path
from urllib.parse import quote

import httpx

from security.artifacts.integrity.config import RegistryConfig
from security.artifacts.integrity.hashing_bridge import (
    DEFAULT_CHUNK_SIZE,
    ArtifactHashError,
    compute_artifact_sha256,
)
from security.artifacts.integrity.models import ArtifactRegistry, RegistryResult
from security.response.redact import redact_secrets

_NAME_SEG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def validate_artifact_coordinates(artifact_name: str, version: str) -> tuple[tuple[str, ...], str]:
    """Validate and normalize artifact name segments and version against traversal/injection."""
    cleaned_name = artifact_name.strip()
    if not cleaned_name or "\\" in cleaned_name or "%" in cleaned_name or "?" in cleaned_name or "#" in cleaned_name:
        raise ValueError("artifact_name contains forbidden characters")
    raw_segments = cleaned_name.split("/")
    if any(not seg or seg in {".", ".."} or not _NAME_SEG_RE.fullmatch(seg) for seg in raw_segments):
        raise ValueError("artifact_name contains invalid or traversal path segments")

    cleaned_ver = version.strip()
    if not _VERSION_RE.fullmatch(cleaned_ver) or ".." in cleaned_ver:
        raise ValueError("version contains invalid characters or traversal sequence")
    return tuple(quote(seg, safe="") for seg in raw_segments), quote(cleaned_ver, safe="")


class _BaseHttpRegistry(ArtifactRegistry):
    """Shared HTTP, TLS, size-limit, digest-verification, and immutability logic."""

    def __init__(
        self,
        config: RegistryConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport

    def _build_client(self) -> httpx.Client:
        if not self._config.enabled:
            raise ValueError(f"Registry adapter '{self.provider_name}' is disabled in config")
        if not self._config.base_url:
            raise ValueError(f"Registry '{self.provider_name}' base_url must be configured")
        if not self._config.repository_name:
            raise ValueError(f"Registry '{self.provider_name}' repository_name must be configured")
        token = self._config.read_token()
        if not token:
            raise ValueError(
                f"Registry credential env var '{self._config.token_env_var or 'UNSET'}' is missing"
            )
        return httpx.Client(
            base_url=self._config.base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": "PipelineGuard-Registry/1.0",
            },
            timeout=self._config.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            verify=self._config.tls_verify,
            transport=self._transport,
        )

    def _artifact_path(self, artifact_name: str, version: str) -> str:
        raise NotImplementedError

    def _extract_remote_digest(self, response: httpx.Response) -> str | None:
        for header in ("X-Checksum-Sha256", "X-Content-SHA256", "X-Amz-Content-Sha256"):
            raw = str(response.headers.get(header, "")).strip().lower()
            if _SHA256_RE.fullmatch(raw):
                return raw
        return None

    def _error_result(
        self,
        operation: str,
        artifact_name: str,
        version: str,
        message: str,
        *,
        http_status: int | None = None,
        immutable: bool | None = None,
    ) -> RegistryResult:
        token = self._config.read_token()
        return RegistryResult(
            ok=False,
            provider=self.provider_name,
            operation=operation,
            artifact_name=artifact_name,
            version=version,
            http_status=http_status,
            immutable=immutable,
            message=redact_secrets(message, (token,) if token else ()),
        )

    def check_immutability(
        self,
        artifact_name: str,
        version: str,
        candidate_sha256: str,
    ) -> RegistryResult:
        """Inspect remote version state: reject overwrites or detect digest mutation."""
        try:
            if not _SHA256_RE.fullmatch(candidate_sha256.strip()):
                raise ValueError("candidate_sha256 must be a valid 64-hex digest")
            norm_candidate = candidate_sha256.strip().lower()
            remote_path = self._artifact_path(artifact_name, version)
            with self._build_client() as client:
                head_resp = client.head(remote_path)
        except httpx.TimeoutException:
            return self._error_result("check_immutability", artifact_name, version, "Registry HEAD timed out")
        except (httpx.HTTPError, ValueError) as exc:
            return self._error_result("check_immutability", artifact_name, version, str(exc))

        if head_resp.status_code == 404:
            return RegistryResult(
                ok=True,
                provider=self.provider_name,
                operation="check_immutability",
                artifact_name=artifact_name,
                version=version,
                sha256=norm_candidate,
                http_status=404,
                immutable=True,
                message="Target version does not exist remotely; upload permitted",
            )

        if head_resp.status_code in {200, 204}:
            remote_sha = self._extract_remote_digest(head_resp)
            if remote_sha is not None and not hmac.compare_digest(remote_sha, norm_candidate):
                return RegistryResult(
                    ok=False,
                    provider=self.provider_name,
                    operation="check_immutability",
                    artifact_name=artifact_name,
                    version=version,
                    sha256=remote_sha,
                    http_status=head_resp.status_code,
                    immutable=False,
                    message=(
                        f"Immutability violation: existing version {version} has digest {remote_sha}, "
                        f"differs from candidate {norm_candidate}"
                    ),
                )
            if self._config.enforce_immutability:
                return RegistryResult(
                    ok=False,
                    provider=self.provider_name,
                    operation="check_immutability",
                    artifact_name=artifact_name,
                    version=version,
                    sha256=remote_sha,
                    http_status=head_resp.status_code,
                    immutable=False,
                    message=f"Immutability policy rejects overwriting existing version {version}",
                )
            return RegistryResult(
                ok=True,
                provider=self.provider_name,
                operation="check_immutability",
                artifact_name=artifact_name,
                version=version,
                sha256=remote_sha,
                http_status=head_resp.status_code,
                immutable=True,
                message="Existing version matches candidate digest and overwrite allowed",
            )

        return self._error_result(
            "check_immutability",
            artifact_name,
            version,
            f"Immutability check failed with HTTP {head_resp.status_code}",
            http_status=head_resp.status_code,
        )

    def upload(self, artifact_path: Path, artifact_name: str, version: str) -> RegistryResult:
        if artifact_path.is_symlink() or not artifact_path.is_file():
            return self._error_result(
                "upload", artifact_name, version, f"Artifact must be a regular non-symlink file: {artifact_path}"
            )
        size = artifact_path.stat().st_size
        if size > self._config.max_artifact_bytes:
            return self._error_result(
                "upload",
                artifact_name,
                version,
                f"Artifact size {size} exceeds limit {self._config.max_artifact_bytes}",
            )
        try:
            digest = compute_artifact_sha256(artifact_path)
            remote_path = self._artifact_path(artifact_name, version)
        except (ArtifactHashError, ValueError) as exc:
            return self._error_result("upload", artifact_name, version, str(exc))

        imm = self.check_immutability(artifact_name, version, digest)
        if not imm.ok:
            return RegistryResult(
                ok=False,
                provider=self.provider_name,
                operation="upload",
                artifact_name=artifact_name,
                version=version,
                sha256=imm.sha256,
                http_status=imm.http_status,
                immutable=False,
                message=imm.message,
            )

        try:
            payload = artifact_path.read_bytes()
            with self._build_client() as client:
                put_resp = client.put(
                    remote_path,
                    content=payload,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "X-Checksum-Sha256": digest,
                        "X-Amz-Content-Sha256": digest,
                    },
                )
        except httpx.TimeoutException:
            return self._error_result("upload", artifact_name, version, "Registry upload timed out")
        except (httpx.HTTPError, ValueError) as exc:
            return self._error_result("upload", artifact_name, version, str(exc))

        if put_resp.status_code in {200, 201, 202, 204}:
            return RegistryResult(
                ok=True,
                provider=self.provider_name,
                operation="upload",
                artifact_name=artifact_name,
                version=version,
                sha256=digest,
                http_status=put_resp.status_code,
                immutable=True,
                message=f"Uploaded {artifact_name}@{version} to {self.provider_name}",
            )
        if put_resp.status_code == 409:
            return self._error_result(
                "upload",
                artifact_name,
                version,
                f"Registry rejected overwrite with HTTP 409 (immutable version {version})",
                http_status=409,
                immutable=False,
            )
        return self._error_result(
            "upload",
            artifact_name,
            version,
            f"Upload failed with HTTP {put_resp.status_code}",
            http_status=put_resp.status_code,
        )

    def fetch(
        self,
        artifact_name: str,
        version: str,
        dest_path: Path,
        *,
        expected_sha256: str | None = None,
    ) -> RegistryResult:
        if dest_path.is_symlink():
            return self._error_result("fetch", artifact_name, version, "Destination path cannot be a symlink")
        norm_expected: str | None = None
        if expected_sha256 is not None:
            if not _SHA256_RE.fullmatch(expected_sha256.strip()):
                return self._error_result("fetch", artifact_name, version, "Malformed expected_sha256")
            norm_expected = expected_sha256.strip().lower()

        try:
            remote_path = self._artifact_path(artifact_name, version)
        except ValueError as exc:
            return self._error_result("fetch", artifact_name, version, str(exc))

        tmp_path = dest_path.with_name(f".{dest_path.name}.pgtmp")
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self._build_client() as client:
                with client.stream("GET", remote_path) as resp:
                    if resp.status_code != 200:
                        return self._error_result(
                            "fetch",
                            artifact_name,
                            version,
                            f"Fetch failed with HTTP {resp.status_code}",
                            http_status=resp.status_code,
                        )
                    remote_hdr_digest = self._extract_remote_digest(resp)
                    total_bytes = 0
                    hasher = hashlib.sha256()
                    with tmp_path.open("wb") as out:
                        for chunk in resp.iter_bytes(chunk_size=DEFAULT_CHUNK_SIZE):
                            total_bytes += len(chunk)
                            if total_bytes > self._config.max_artifact_bytes:
                                raise ValueError(
                                    f"Fetched artifact exceeds max_artifact_bytes ({self._config.max_artifact_bytes})"
                                )
                            out.write(chunk)
                            hasher.update(chunk)
                    actual_digest = hasher.hexdigest()

            ref_digest = norm_expected or remote_hdr_digest
            if ref_digest is None:
                tmp_path.unlink(missing_ok=True)
                return self._error_result(
                    "fetch",
                    artifact_name,
                    version,
                    "Missing trusted expected_sha256 and remote digest header (fail-closed)",
                )
            if not hmac.compare_digest(actual_digest, ref_digest):
                tmp_path.unlink(missing_ok=True)
                return self._error_result(
                    "fetch",
                    artifact_name,
                    version,
                    f"Fetched artifact digest mismatch: expected {ref_digest}, got {actual_digest}",
                )
            tmp_path.replace(dest_path)
            return RegistryResult(
                ok=True,
                provider=self.provider_name,
                operation="fetch",
                artifact_name=artifact_name,
                version=version,
                sha256=actual_digest,
                http_status=200,
                message=f"Fetched and SHA-256 verified {artifact_name}@{version}",
            )
        except httpx.TimeoutException:
            tmp_path.unlink(missing_ok=True)
            return self._error_result("fetch", artifact_name, version, "Registry fetch timed out")
        except (httpx.HTTPError, ValueError, OSError) as exc:
            tmp_path.unlink(missing_ok=True)
            return self._error_result("fetch", artifact_name, version, str(exc))

    def verify_remote_digest(
        self,
        artifact_name: str,
        version: str,
        expected_sha256: str,
    ) -> RegistryResult:
        if not _SHA256_RE.fullmatch(expected_sha256.strip()):
            return self._error_result("verify_remote_digest", artifact_name, version, "Malformed expected_sha256")
        norm_expected = expected_sha256.strip().lower()
        try:
            remote_path = self._artifact_path(artifact_name, version)
            with self._build_client() as client:
                head_resp = client.head(remote_path)
        except httpx.TimeoutException:
            return self._error_result("verify_remote_digest", artifact_name, version, "HEAD request timed out")
        except (httpx.HTTPError, ValueError) as exc:
            return self._error_result("verify_remote_digest", artifact_name, version, str(exc))

        if head_resp.status_code not in {200, 204}:
            return self._error_result(
                "verify_remote_digest",
                artifact_name,
                version,
                f"Remote metadata check failed with HTTP {head_resp.status_code}",
                http_status=head_resp.status_code,
            )
        remote_digest = self._extract_remote_digest(head_resp)
        if remote_digest is None:
            return self._error_result(
                "verify_remote_digest",
                artifact_name,
                version,
                "Registry did not return a SHA-256 digest header",
                http_status=head_resp.status_code,
            )
        matched = hmac.compare_digest(remote_digest, norm_expected)
        return RegistryResult(
            ok=matched,
            provider=self.provider_name,
            operation="verify_remote_digest",
            artifact_name=artifact_name,
            version=version,
            sha256=remote_digest,
            http_status=head_resp.status_code,
            message="Remote digest verified" if matched else "Remote digest mismatch",
        )


class ArtifactoryAdapter(_BaseHttpRegistry):
    """JFrog Artifactory repository REST adapter."""

    provider_name = "artifactory"

    def _artifact_path(self, artifact_name: str, version: str) -> str:
        segs, ver = validate_artifact_coordinates(artifact_name, version)
        repo = quote(self._config.repository_name, safe="")
        return f"/{repo}/{'/'.join(segs)}/{ver}/{segs[-1]}-{ver}.bin"


class NexusAdapter(_BaseHttpRegistry):
    """Sonatype Nexus 3 raw/hosted repository REST adapter."""

    provider_name = "nexus"

    def _artifact_path(self, artifact_name: str, version: str) -> str:
        segs, ver = validate_artifact_coordinates(artifact_name, version)
        repo = quote(self._config.repository_name, safe="")
        return f"/repository/{repo}/{'/'.join(segs)}/{ver}/{segs[-1]}-{ver}.bin"


class CodeArtifactAdapter(_BaseHttpRegistry):
    """AWS CodeArtifact generic package asset adapter."""

    provider_name = "codeartifact"

    def _artifact_path(self, artifact_name: str, version: str) -> str:
        segs, ver = validate_artifact_coordinates(artifact_name, version)
        domain = quote(self._config.domain_name or "default", safe="")
        repo = quote(self._config.repository_name, safe="")
        pkg = quote(".".join(segs), safe="")
        return f"/v1/package/version/assets/{domain}/{repo}/{pkg}/{ver}/{segs[-1]}-{ver}.bin"
