"""Typed models and interfaces for artifact signing, SLSA provenance, and registries."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SignatureResult:
    """Result of signing or verifying an artifact signature."""

    ok: bool
    verified: bool
    backend: str
    mode: str
    artifact_path: str
    signature_path: str
    artifact_sha256: str | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProvenanceResult:
    """Result of validating an in-toto/SLSA provenance attestation."""

    verified: bool
    achieved_slsa_level: int
    required_slsa_level: int
    statement_type: str
    predicate_type: str
    builder_id: str | None
    source_repo: str | None
    source_ref: str | None
    commit_sha: str | None
    digest_algorithm: str | None
    subject_digest: str | None
    failures: tuple[str, ...] = ()


@dataclass(frozen=True)
class RegistryResult:
    """Result of an artifact registry operation (upload, fetch, digest check, immutability)."""

    ok: bool
    provider: str
    operation: str
    artifact_name: str
    version: str
    sha256: str | None = None
    http_status: int | None = None
    immutable: bool | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


class Signer(ABC):
    """Abstract interface for artifact signature creation and verification."""

    backend_name: str

    @abstractmethod
    def sign(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        """Sign an artifact file and persist its detached signature."""

    @abstractmethod
    def verify(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        """Verify an artifact against a detached signature (must fail closed)."""


class ArtifactRegistry(ABC):
    """Abstract interface for immutable artifact storage registries."""

    provider_name: str

    @abstractmethod
    def upload(self, artifact_path: Path, artifact_name: str, version: str) -> RegistryResult:
        """Upload an artifact if immutability rules permit."""

    @abstractmethod
    def fetch(
        self,
        artifact_name: str,
        version: str,
        dest_path: Path,
        *,
        expected_sha256: str | None = None,
    ) -> RegistryResult:
        """Fetch an artifact and cryptographically verify its SHA-256 digest."""

    @abstractmethod
    def verify_remote_digest(
        self,
        artifact_name: str,
        version: str,
        expected_sha256: str,
    ) -> RegistryResult:
        """Verify stored remote digest matches expected_sha256."""

    @abstractmethod
    def check_immutability(
        self,
        artifact_name: str,
        version: str,
        candidate_sha256: str,
    ) -> RegistryResult:
        """Verify whether uploading candidate_sha256 would violate version immutability."""
