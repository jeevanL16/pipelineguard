"""Tests for D2 in-toto / SLSA v0.2 and v1 provenance parsing and level verification."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from security.artifacts.integrity.config import ProvenancePolicyConfig
from security.artifacts.integrity.provenance import verify_provenance


def _policy(**overrides: Any) -> ProvenancePolicyConfig:
    defaults: dict[str, Any] = {
        "enabled": True,
        "allowed_builders": ("https://github.com/slsa-framework/builder@v1",),
        "allowed_source_repos": ("https://github.com/acme/webapp",),
        "allowed_refs": ("refs/heads/main",),
        "min_digest_algorithm": "sha256",
        "require_commit_sha": True,
        "required_slsa_level": 2,
    }
    defaults.update(overrides)
    return ProvenancePolicyConfig(**defaults)


def _v1_statement(sha256_hex: str) -> dict[str, Any]:
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [{"name": "app.tar.gz", "digest": {"sha256": sha256_hex}}],
        "predicateType": "https://slsa.dev/provenance/v1",
        "predicate": {
            "buildDefinition": {
                "buildType": "https://slsa-framework.github.io/github-actions-buildtypes/workflow/v1",
                "externalParameters": {"ref": "refs/heads/main"},
                "resolvedDependencies": [
                    {
                        "uri": "git+https://github.com/acme/webapp@refs/heads/main",
                        "digest": {"gitCommit": "a" * 40},
                    }
                ],
            },
            "runDetails": {
                "builder": {"id": "https://github.com/slsa-framework/builder@v1"},
                "metadata": {"invocationId": "run-123"},
            },
        },
    }


def _v02_statement(sha256_hex: str) -> dict[str, Any]:
    return {
        "_type": "https://in-toto.io/Statement/v0.1",
        "subject": [{"name": "app.tar.gz", "digest": {"sha256": sha256_hex}}],
        "predicateType": "https://slsa.dev/provenance/v0.2",
        "predicate": {
            "builder": {"id": "https://github.com/slsa-framework/builder@v1"},
            "buildType": "https://github.com/Attestations/GitHubActionsWorkflow@v1",
            "invocation": {
                "configSource": {
                    "uri": "git+https://github.com/acme/webapp@refs/heads/main",
                    "digest": {"sha1": "b" * 40},
                }
            },
            "metadata": {"buildInvocationId": "inv-1"},
            "materials": [
                {"uri": "git+https://github.com/acme/webapp", "digest": {"sha1": "b" * 40}}
            ],
        },
    }


def test_v1_and_v02_provenance_levels_computed_strictly_from_evidence(tmp_path: Path) -> None:
    art = tmp_path / "app.tar.gz"
    art.write_bytes(b"clean build artifact")
    digest = hashlib.sha256(b"clean build artifact").hexdigest()

    p_v1 = tmp_path / "v1.intoto.jsonl"
    p_v1.write_text(json.dumps(_v1_statement(digest)), encoding="utf-8")

    p_v02 = tmp_path / "v02.intoto.json"
    p_v02.write_text(json.dumps(_v02_statement(digest)), encoding="utf-8")

    # Without cryptographic signature verification, cannot claim level >= 2
    unverified_sig = verify_provenance(art, p_v1, _policy(required_slsa_level=2), signature_verified=False)
    assert unverified_sig.verified is False
    assert unverified_sig.achieved_slsa_level == 1
    assert any("signature_verified" in f for f in unverified_sig.failures)

    # Same file satisfies required_slsa_level=1 cleanly
    l1_only = verify_provenance(art, p_v1, _policy(required_slsa_level=1), signature_verified=False)
    assert l1_only.verified is True and l1_only.achieved_slsa_level == 1

    # With signature_verified=True + complete metadata, both v1 and v0.2 achieve Level 3
    res_v1 = verify_provenance(art, p_v1, _policy(required_slsa_level=3), signature_verified=True)
    res_v02 = verify_provenance(art, p_v02, _policy(required_slsa_level=3), signature_verified=True)
    assert res_v1.verified is True and res_v1.achieved_slsa_level == 3
    assert res_v02.verified is True and res_v02.achieved_slsa_level == 3


def test_provenance_rejects_malformed_weak_digest_mismatch_builder_and_repo(tmp_path: Path) -> None:
    art = tmp_path / "app.tar.gz"
    art.write_bytes(b"real bytes")
    real_digest = hashlib.sha256(b"real bytes").hexdigest()

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert verify_provenance(art, bad_json, _policy()).verified is False

    # Weak SHA-1 only subject digest rejected when min_digest_algorithm=sha256
    weak_stmt = _v1_statement(real_digest)
    weak_stmt["subject"] = [{"name": "app.tar.gz", "digest": {"sha1": "a" * 40}}]
    weak_file = tmp_path / "weak.json"
    weak_file.write_text(json.dumps(weak_stmt), encoding="utf-8")
    res_weak = verify_provenance(art, weak_file, _policy(required_slsa_level=1))
    assert res_weak.verified is False and res_weak.achieved_slsa_level == 0
    assert any("sha256" in f for f in res_weak.failures)

    # Subject digest mismatch rejected
    mismatch_file = tmp_path / "mismatch.json"
    mismatch_file.write_text(json.dumps(_v1_statement("0" * 64)), encoding="utf-8")
    res_mis = verify_provenance(art, mismatch_file, _policy(required_slsa_level=1))
    assert res_mis.verified is False and any("mismatch" in f.lower() for f in res_mis.failures)

    # Unknown builder + wrong repo + wrong ref reported clearly
    evil_stmt = _v1_statement(real_digest)
    evil_stmt["predicate"]["runDetails"]["builder"]["id"] = "https://evil.builder/x"
    evil_stmt["predicate"]["buildDefinition"]["resolvedDependencies"][0]["uri"] = (
        "git+https://github.com/evil/repo@refs/heads/exploit"
    )
    evil_file = tmp_path / "evil.json"
    evil_file.write_text(json.dumps(evil_stmt), encoding="utf-8")
    res_evil = verify_provenance(art, evil_file, _policy(required_slsa_level=2), signature_verified=True)
    assert res_evil.verified is False
    assert any("Builder ID" in f for f in res_evil.failures)
    assert any("Source repository" in f for f in res_evil.failures)
    assert any("Source ref" in f for f in res_evil.failures)
