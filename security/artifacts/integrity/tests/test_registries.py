"""Tests for D3/D4 registry adapters (Artifactory, Nexus, CodeArtifact), traversal, and immutability."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest

from security.artifacts.integrity.config import RegistryConfig
from security.artifacts.integrity.registries import (
    ArtifactoryAdapter,
    CodeArtifactAdapter,
    NexusAdapter,
    validate_artifact_coordinates,
)


def _reg_cfg(provider: str, *, enforce_immutability: bool = True, max_bytes: int = 1024 * 1024) -> RegistryConfig:
    return RegistryConfig(
        enabled=True,
        provider=provider,
        base_url="https://registry.example.internal",
        repository_name="pg-repo",
        domain_name="pg-domain",
        token_env_var="PG_REG_TOKEN",
        timeout_seconds=5.0,
        max_artifact_bytes=max_bytes,
        tls_verify=True,
        enforce_immutability=enforce_immutability,
    )


def _dummy_token() -> str:
    return "pgreg_" + ("k7m8" * 5)


def test_coordinate_validation_blocks_path_traversal() -> None:
    segs, ver = validate_artifact_coordinates("team-a/pkg-one", "1.2.3")
    assert segs == ("team-a", "pkg-one")
    assert ver == "1.2.3"

    for bad_name in ("../secret", "a/../../b", "a%2e%2e/b", "a\\b", "-leading", "a?q=1"):
        with pytest.raises(ValueError):
            validate_artifact_coordinates(bad_name, "1.0.0")

    for bad_ver in ("1.0/../2.0", "1.0/2.0", ".hidden", "1.0?x"):
        with pytest.raises(ValueError):
            validate_artifact_coordinates("pkg", bad_ver)


@pytest.mark.parametrize("adapter_cls,provider_name", [
    (ArtifactoryAdapter, "artifactory"),
    (NexusAdapter, "nexus"),
    (CodeArtifactAdapter, "codeartifact"),
])
def test_registry_upload_fetch_verify_and_immutability_checks(
    adapter_cls: type[ArtifactoryAdapter] | type[NexusAdapter] | type[CodeArtifactAdapter],
    provider_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PG_REG_TOKEN", _dummy_token())
    stored: dict[str, tuple[bytes, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "HEAD":
            if path not in stored:
                return httpx.Response(404)
            return httpx.Response(200, headers={"X-Checksum-Sha256": stored[path][1]})
        if request.method == "PUT":
            sha = request.headers.get("X-Checksum-Sha256", "")
            stored[path] = (request.content, sha)
            return httpx.Response(201)
        if request.method == "GET":
            if path not in stored:
                return httpx.Response(404)
            data, sha = stored[path]
            return httpx.Response(200, content=data, headers={"X-Checksum-Sha256": sha})
        return httpx.Response(405)

    adapter = adapter_cls(_reg_cfg(provider_name), transport=httpx.MockTransport(handler))
    art = tmp_path / "build.bin"
    art.write_bytes(b"immutable release payload")
    digest = hashlib.sha256(b"immutable release payload").hexdigest()

    # Upload fresh version succeeds
    up = adapter.upload(art, "org/svc", "1.0.0")
    assert up.ok is True and up.sha256 == digest

    # Verify remote digest passes for expected and fails for wrong digest
    assert adapter.verify_remote_digest("org/svc", "1.0.0", digest).ok is True
    assert adapter.verify_remote_digest("org/svc", "1.0.0", "0" * 64).ok is False

    # Re-uploading same or modified artifact for existing version fails closed (immutability!)
    tampered = tmp_path / "tampered.bin"
    tampered.write_bytes(b"evil modified payload")
    reup_same = adapter.upload(art, "org/svc", "1.0.0")
    reup_diff = adapter.upload(tampered, "org/svc", "1.0.0")
    assert reup_same.ok is False and reup_same.immutable is False
    assert reup_diff.ok is False and "differs" in reup_diff.message.lower()

    # Fetch verifies digest cleanly
    dest = tmp_path / "downloaded.bin"
    fetched = adapter.fetch("org/svc", "1.0.0", dest, expected_sha256=digest)
    assert fetched.ok is True and dest.read_bytes() == b"immutable release payload"

    # Fetch rejects mismatched expected digest and never leaves corrupt file
    bad_dest = tmp_path / "corrupt.bin"
    bad_fetch = adapter.fetch("org/svc", "1.0.0", bad_dest, expected_sha256="f" * 64)
    assert bad_fetch.ok is False and not bad_dest.exists()


@pytest.mark.parametrize("status_code", [401, 403, 404, 409, 502])
def test_registry_http_errors_and_timeout_and_size_limit(
    status_code: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = _dummy_token()
    monkeypatch.setenv("PG_REG_TOKEN", token)

    def err_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(404)
        return httpx.Response(status_code, text=f"token={token}")

    adapter = ArtifactoryAdapter(_reg_cfg("artifactory", max_bytes=16), transport=httpx.MockTransport(err_handler))
    art = tmp_path / "small.bin"
    art.write_bytes(b"123456")

    res = adapter.upload(art, "pkg", "1.0.0")
    assert res.ok is False and res.http_status == status_code
    assert token not in res.message

    # Size limit check on upload
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * 32)
    assert adapter.upload(big, "pkg", "1.0.1").ok is False

    # Size limit check on fetch
    def stream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"y" * 32, headers={"X-Checksum-Sha256": "a" * 64})

    big_fetch = ArtifactoryAdapter(_reg_cfg("artifactory", max_bytes=16), transport=httpx.MockTransport(stream_handler))
    dest = tmp_path / "too_big.bin"
    assert big_fetch.fetch("pkg", "1.0.0", dest).ok is False and not dest.exists()

    # Timeout check
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    to_adapter = NexusAdapter(_reg_cfg("nexus"), transport=httpx.MockTransport(timeout_handler))
    assert "timed out" in to_adapter.upload(art, "pkg", "1.0.0").message.lower()
    assert "timed out" in to_adapter.fetch("pkg", "1.0.0", dest, expected_sha256="a" * 64).message.lower()
