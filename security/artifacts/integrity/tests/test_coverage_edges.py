"""Targeted coverage tests for config, hashing_bridge, provenance, registries, and signing branches."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from security.artifacts.integrity.config import (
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
)
from security.artifacts.integrity.provenance import verify_provenance
from security.artifacts.integrity.registries import ArtifactoryAdapter, NexusAdapter
from security.artifacts.integrity.signing import CosignSigner, LocalEd25519Signer


def test_config_validation_all_error_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"enabled": "yes"})

    monkeypatch.setenv("PIPELINEGUARD_ARTIFACT_INTEGRITY_ENABLED", "invalid")
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({})
    monkeypatch.delenv("PIPELINEGUARD_ARTIFACT_INTEGRITY_ENABLED", raising=False)

    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": "bad"})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": {"mode": "ssh"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": {"binary_path": ""}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": {"oidc_issuer": "http://insecure.example"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": {"rekor_url": "https://user:pass@rekor.example"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"cosign": {"timeout_seconds": 0.1}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"ed25519": {"private_key_env_var": "lower_bad"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"ed25519": {"public_key_env_var": "lower_bad"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"provenance": {"min_digest_algorithm": "md5"}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"provenance": {"allowed_builders": [""]}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"provenance": {"required_slsa_level": 9}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"registries": {"art": {"provider": "unknown"}}})
    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"registries": {"art": {"provider": "nexus", "token_env_var": "bad"}}})

    bad_file = tmp_path / "list.yml"
    bad_file.write_text("- item\n", encoding="utf-8")
    with pytest.raises(ArtifactIntegrityConfigError):
        load_integrity_config_file(bad_file)


def test_hashing_bridge_sha384_sha512_and_errors(tmp_path: Path) -> None:
    f = tmp_path / "data.bin"
    f.write_bytes(b"pipelineguard-digest-test")
    assert compute_artifact_digest(f, "sha384") == hashlib.sha384(b"pipelineguard-digest-test").hexdigest()
    assert compute_artifact_digest(f, "sha512") == hashlib.sha512(b"pipelineguard-digest-test").hexdigest()
    with pytest.raises(ValueError):
        compute_artifact_digest(f, "md5")
    with pytest.raises(ArtifactHashError):
        compute_artifact_digest(tmp_path / "missing.bin", "sha512")


def test_signing_edge_paths(tmp_path: Path) -> None:
    art = tmp_path / "artifact.bin"
    art.write_bytes(b"hello")
    dashed = tmp_path / "-bad.bin"
    dashed.write_bytes(b"hello")

    cosign_keyed = CosignSigner(CosignConfig(enabled=True, mode="keyed", key_ref=""))
    assert cosign_keyed.sign(art, tmp_path / "a.sig").ok is False
    assert cosign_keyed.verify(art, tmp_path / "a.sig").verified is False

    cosign_missing_art = CosignSigner(CosignConfig(enabled=True))
    assert cosign_missing_art.sign(tmp_path / "nope.bin", tmp_path / "a.sig").ok is False
    assert cosign_missing_art.verify(tmp_path / "nope.bin", tmp_path / "a.sig").verified is False

    empty_sig = tmp_path / "empty.sig"
    empty_sig.write_bytes(b"")
    assert cosign_missing_art.verify(art, empty_sig).verified is False

    ed = LocalEd25519Signer(Ed25519Config(enabled=True))
    assert ed.sign(art, tmp_path / "x.sig").ok is False
    assert ed.verify(tmp_path / "nope.bin", empty_sig).verified is False


def test_provenance_edge_paths(tmp_path: Path) -> None:
    art = tmp_path / "app.bin"
    art.write_bytes(b"payload")
    digest = hashlib.sha256(b"payload").hexdigest()
    pol = ProvenancePolicyConfig(
        enabled=True,
        allowed_builders=(),
        allowed_source_repos=(),
        require_commit_sha=True,
        required_slsa_level=1,
    )

    assert verify_provenance(tmp_path / "missing.bin", tmp_path / "p.json", pol).verified is False

    bad_type = tmp_path / "bad_type.json"
    bad_type.write_text(json.dumps({"_type": "wrong", "predicateType": "wrong"}), encoding="utf-8")
    assert verify_provenance(art, bad_type, pol).verified is False

    no_subj = tmp_path / "no_subj.json"
    no_subj.write_text(
        json.dumps(
            {
                "_type": "https://in-toto.io/Statement/v1",
                "predicateType": "https://slsa.dev/provenance/v1",
                "predicate": {},
                "subject": [],
            }
        ),
        encoding="utf-8",
    )
    res = verify_provenance(art, no_subj, pol)
    assert res.verified is False and res.failures

    # v0.2 fallback to materials without configSource
    v02_mat = tmp_path / "v02_mat.json"
    v02_mat.write_text(
        json.dumps(
            {
                "_type": "https://in-toto.io/Statement/v0.1",
                "predicateType": "https://slsa.dev/provenance/v0.2",
                "subject": [{"digest": {"sha256": digest}}],
                "predicate": {
                    "builder": {"id": "https://b.test"},
                    "buildType": "https://bt.test",
                    "materials": [{"uri": "git+https://github.com/org/repo", "digest": {"sha1": "c" * 40}}],
                },
            }
        ),
        encoding="utf-8",
    )
    mat_pol = ProvenancePolicyConfig(
        enabled=True,
        allowed_builders=("https://b.test",),
        allowed_source_repos=("https://github.com/org/repo",),
        required_slsa_level=1,
    )
    mat_res = verify_provenance(art, v02_mat, mat_pol)
    assert mat_res.verified is True and mat_res.achieved_slsa_level == 1


def test_registry_disabled_missing_config_and_allow_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disabled = ArtifactoryAdapter(RegistryConfig(enabled=False, provider="artifactory"))
    assert disabled.check_immutability("pkg", "1.0.0", "a" * 64).ok is False

    monkeypatch.setenv("PG_REG_TOK", "pgreg_" + ("x" * 16))
    no_header = NexusAdapter(
        RegistryConfig(
            enabled=True,
            provider="nexus",
            base_url="https://reg.test",
            repository_name="raw",
            token_env_var="PG_REG_TOK",
            enforce_immutability=False,
        ),
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"abc")),
    )
    # No digest header + no expected_sha256 -> fetch & verify_remote_digest fail closed
    assert no_header.fetch("pkg", "1.0.0", tmp_path / "out.bin").ok is False
    assert no_header.verify_remote_digest("pkg", "1.0.0", "a" * 64).ok is False
    # Existing version with enforce_immutability=False permits overwrite check when digest missing/matching
    assert no_header.check_immutability("pkg", "1.0.0", "a" * 64).ok is True
