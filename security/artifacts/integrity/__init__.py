"""Extended Artifact Integrity package (Signing, SLSA Provenance, Registry Adapters)."""

from security.artifacts.integrity.config import (
    ArtifactIntegrityConfig,
    ArtifactIntegrityConfigError,
    CosignConfig,
    Ed25519Config,
    ProvenancePolicyConfig,
    RegistryConfig,
    load_integrity_config_file,
    validate_integrity_config,
)
from security.artifacts.integrity.hashing_bridge import (
    ArtifactHashError,
    compute_artifact_digest,
    compute_artifact_sha256,
)
from security.artifacts.integrity.models import (
    ArtifactRegistry,
    ProvenanceResult,
    RegistryResult,
    SignatureResult,
    Signer,
)
from security.artifacts.integrity.provenance import verify_provenance
from security.artifacts.integrity.registries import (
    ArtifactoryAdapter,
    CodeArtifactAdapter,
    NexusAdapter,
    validate_artifact_coordinates,
)
from security.artifacts.integrity.signing import CosignSigner, LocalEd25519Signer

__all__ = [
    "ArtifactHashError",
    "ArtifactIntegrityConfig",
    "ArtifactIntegrityConfigError",
    "ArtifactRegistry",
    "ArtifactoryAdapter",
    "CodeArtifactAdapter",
    "CosignConfig",
    "CosignSigner",
    "Ed25519Config",
    "LocalEd25519Signer",
    "NexusAdapter",
    "ProvenancePolicyConfig",
    "ProvenanceResult",
    "RegistryConfig",
    "RegistryResult",
    "SignatureResult",
    "Signer",
    "compute_artifact_digest",
    "compute_artifact_sha256",
    "load_integrity_config_file",
    "validate_artifact_coordinates",
    "validate_integrity_config",
    "verify_provenance",
]
