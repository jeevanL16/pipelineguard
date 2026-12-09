"""Read-only bridge reusing security/artifacts/artifact_hashing.py without modifying it."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from typing import Any

_LEGACY_HASHING_PATH = Path(__file__).resolve().parents[1] / "artifact_hashing.py"
_SPEC = importlib.util.spec_from_file_location("_pg_legacy_artifact_hashing", _LEGACY_HASHING_PATH)
if _SPEC is None or _SPEC.loader is None:  # pragma: no cover
    raise ImportError(f"Could not load legacy artifact_hashing at {_LEGACY_HASHING_PATH}")
_MOD: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

ArtifactHashError: type[Exception] = _MOD.ArtifactHashError
DEFAULT_CHUNK_SIZE: int = int(_MOD.DEFAULT_CHUNK_SIZE)


def compute_artifact_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest using the unmodified artifact_hashing.calculate_sha256."""
    return str(_MOD.calculate_sha256(file_path))


def compute_artifact_digest(file_path: Path, algorithm: str) -> str:
    """Compute SHA-256/384/512 hex digest of a regular non-symlink artifact."""
    norm = algorithm.strip().lower()
    if norm == "sha256":
        return compute_artifact_sha256(file_path)
    if norm not in {"sha384", "sha512"}:
        raise ValueError(f"Unsupported strong digest algorithm: {algorithm!r}")
    if file_path.is_symlink() or not file_path.is_file():
        raise ArtifactHashError(f"Artifact is not a regular non-symlink file: {file_path}")
    hasher = hashlib.new(norm)
    with file_path.open("rb") as handle:
        while chunk := handle.read(DEFAULT_CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()
