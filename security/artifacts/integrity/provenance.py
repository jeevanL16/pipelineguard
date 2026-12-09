"""in-toto / SLSA provenance (v0.2 and v1) parser, verifier, and evidence-based level evaluator."""

from __future__ import annotations

import hmac
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from security.artifacts.integrity.config import ProvenancePolicyConfig
from security.artifacts.integrity.hashing_bridge import ArtifactHashError, compute_artifact_digest
from security.artifacts.integrity.models import ProvenanceResult

_STATEMENT_TYPES = frozenset(
    {
        "https://in-toto.io/Statement/v0.1",
        "https://in-toto.io/Statement/v1",
    }
)
_SLSA_V02 = "https://slsa.dev/provenance/v0.2"
_SLSA_V1 = "https://slsa.dev/provenance/v1"
_ALG_RANK: dict[str, int] = {"sha256": 1, "sha384": 2, "sha512": 3}
_SHA_HEX_RE = re.compile(r"^[0-9a-fA-F]{40,128}$")
_MAX_PROVENANCE_BYTES = 2 * 1024 * 1024


def _normalize_repo_uri(raw_uri: str | None) -> tuple[str | None, str | None]:
    """Strip git+ prefixes and split optional @ref suffix into (repo_uri, ref)."""
    if not raw_uri or not isinstance(raw_uri, str):
        return None, None
    cleaned = raw_uri.strip()
    if cleaned.startswith("git+"):
        cleaned = cleaned[4:]
    if "@" in cleaned:
        repo_part, ref_part = cleaned.split("@", 1)
        return repo_part.rstrip("/"), ref_part.strip() or None
    return cleaned.rstrip("/"), None


def _extract_v02(predicate: Mapping[str, Any]) -> dict[str, Any]:
    builder = predicate.get("builder")
    builder_id = str(builder.get("id")).strip() if isinstance(builder, Mapping) and builder.get("id") else None
    build_type = str(predicate.get("buildType", "")).strip() or None
    invocation = predicate.get("invocation") if isinstance(predicate.get("invocation"), Mapping) else {}
    config_src = invocation.get("configSource") if isinstance(invocation.get("configSource"), Mapping) else {}
    repo_uri, uri_ref = _normalize_repo_uri(
        str(config_src.get("uri")) if isinstance(config_src.get("uri"), str) else None
    )
    src_digest = config_src.get("digest") if isinstance(config_src.get("digest"), Mapping) else {}
    commit_sha = _pick_commit_sha(src_digest)
    params = invocation.get("parameters") if isinstance(invocation.get("parameters"), Mapping) else {}
    source_ref = uri_ref or (str(params.get("ref")).strip() if isinstance(params.get("ref"), str) else None)
    materials = predicate.get("materials")
    has_materials = isinstance(materials, list) and len(materials) > 0
    if not repo_uri and has_materials and isinstance(materials[0], Mapping):
        repo_uri, mat_ref = _normalize_repo_uri(
            str(materials[0].get("uri")) if isinstance(materials[0].get("uri"), str) else None
        )
        source_ref = source_ref or mat_ref
        mat_digest = materials[0].get("digest") if isinstance(materials[0].get("digest"), Mapping) else {}
        commit_sha = commit_sha or _pick_commit_sha(mat_digest)
    metadata = predicate.get("metadata") if isinstance(predicate.get("metadata"), Mapping) else {}
    completeness = metadata.get("completeness") if isinstance(metadata.get("completeness"), Mapping) else {}
    has_isolated_meta = bool(metadata.get("buildInvocationId") or completeness.get("parameters"))
    return {
        "builder_id": builder_id,
        "build_type": build_type,
        "source_repo": repo_uri,
        "source_ref": source_ref,
        "commit_sha": commit_sha,
        "has_dependencies": has_materials,
        "has_invocation_metadata": has_isolated_meta,
    }


def _extract_v1(predicate: Mapping[str, Any]) -> dict[str, Any]:
    run_details = predicate.get("runDetails") if isinstance(predicate.get("runDetails"), Mapping) else {}
    builder = run_details.get("builder") if isinstance(run_details.get("builder"), Mapping) else {}
    builder_id = str(builder.get("id")).strip() if builder.get("id") else None
    build_def = predicate.get("buildDefinition") if isinstance(predicate.get("buildDefinition"), Mapping) else {}
    build_type = str(build_def.get("buildType", "")).strip() or None
    deps = build_def.get("resolvedDependencies")
    has_deps = isinstance(deps, list) and len(deps) > 0

    repo_uri: str | None = None
    source_ref: str | None = None
    commit_sha: str | None = None
    if has_deps:
        for dep in deps:
            if not isinstance(dep, Mapping):
                continue
            cand_repo, cand_ref = _normalize_repo_uri(
                str(dep.get("uri")) if isinstance(dep.get("uri"), str) else None
            )
            dep_digest = dep.get("digest") if isinstance(dep.get("digest"), Mapping) else {}
            cand_sha = _pick_commit_sha(dep_digest)
            if cand_repo and repo_uri is None:
                repo_uri = cand_repo
                source_ref = cand_ref
                commit_sha = cand_sha
            if cand_sha and commit_sha is None:
                commit_sha = cand_sha

    ext_params = build_def.get("externalParameters") if isinstance(build_def.get("externalParameters"), Mapping) else {}
    if not source_ref and isinstance(ext_params.get("ref"), str):
        source_ref = ext_params["ref"].strip() or None
    metadata = run_details.get("metadata") if isinstance(run_details.get("metadata"), Mapping) else {}
    has_meta = bool(metadata.get("invocationId"))
    return {
        "builder_id": builder_id,
        "build_type": build_type,
        "source_repo": repo_uri,
        "source_ref": source_ref,
        "commit_sha": commit_sha,
        "has_dependencies": has_deps,
        "has_invocation_metadata": has_meta,
    }


def _pick_commit_sha(digest_map: Mapping[str, Any]) -> str | None:
    for key in ("gitCommit", "sha1", "sha256"):
        val = digest_map.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _verify_subject_digest(
    statement: Mapping[str, Any],
    artifact_path: Path,
    min_alg: str,
) -> tuple[bool, str | None, str | None, str | None]:
    """Check subject entry digest against artifact bytes using >= min_alg strength."""
    subjects = statement.get("subject")
    if not isinstance(subjects, list) or not subjects:
        return False, None, None, "Provenance statement has no 'subject' entries"

    min_rank = _ALG_RANK.get(min_alg, 1)
    cached_digests: dict[str, str] = {}
    weak_algs_seen: list[str] = []
    strong_digest_found = False

    for item in subjects:
        if not isinstance(item, Mapping):
            continue
        digest_map = item.get("digest")
        if not isinstance(digest_map, Mapping):
            continue
        for raw_alg, raw_val in digest_map.items():
            alg = str(raw_alg).strip().lower()
            rank = _ALG_RANK.get(alg)
            if rank is None or rank < min_rank:
                weak_algs_seen.append(alg)
                continue
            strong_digest_found = True
            if not isinstance(raw_val, str):
                continue
            expected_hex = raw_val.strip().lower()
            if alg not in cached_digests:
                cached_digests[alg] = compute_artifact_digest(artifact_path, alg)
            if hmac.compare_digest(cached_digests[alg], expected_hex):
                return True, alg, expected_hex, None

    if not strong_digest_found:
        return (
            False,
            None,
            None,
            f"Subject lacks a digest algorithm >= {min_alg} (found: {', '.join(weak_algs_seen) or 'none'})",
        )
    return False, None, None, f"Subject digest mismatch against artifact ({artifact_path.name})"


def verify_provenance(
    artifact_path: Path,
    provenance_path: Path,
    policy: ProvenancePolicyConfig,
    *,
    signature_verified: bool = False,
) -> ProvenanceResult:
    """Parse and verify an in-toto/SLSA v0.2 or v1 provenance file against policy."""
    def _fail_result(
        msg: str,
        *,
        stmt_type: str = "",
        pred_type: str = "",
    ) -> ProvenanceResult:
        return ProvenanceResult(
            verified=False,
            achieved_slsa_level=0,
            required_slsa_level=policy.required_slsa_level,
            statement_type=stmt_type,
            predicate_type=pred_type,
            builder_id=None,
            source_repo=None,
            source_ref=None,
            commit_sha=None,
            digest_algorithm=None,
            subject_digest=None,
            failures=(msg,),
        )

    if artifact_path.is_symlink() or not artifact_path.is_file():
        return _fail_result(f"Artifact must be a regular non-symlink file: {artifact_path}")
    if provenance_path.is_symlink() or not provenance_path.is_file():
        return _fail_result(f"Provenance file must be a regular non-symlink file: {provenance_path}")

    raw_bytes = provenance_path.read_bytes()
    if len(raw_bytes) > _MAX_PROVENANCE_BYTES:
        return _fail_result("Provenance JSON exceeds maximum size limit")

    try:
        statement = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _fail_result("Malformed JSON in provenance file")

    if not isinstance(statement, Mapping):
        return _fail_result("Provenance root must be a JSON object")

    stmt_type = str(statement.get("_type", "")).strip()
    pred_type = str(statement.get("predicateType", "")).strip()
    if stmt_type not in _STATEMENT_TYPES:
        return _fail_result(f"Unsupported in-toto statement type: {stmt_type!r}", stmt_type=stmt_type, pred_type=pred_type)

    if pred_type not in {_SLSA_V02, _SLSA_V1}:
        return _fail_result(f"Unsupported SLSA predicateType: {pred_type!r}", stmt_type=stmt_type, pred_type=pred_type)

    predicate = statement.get("predicate")
    if not isinstance(predicate, Mapping):
        return _fail_result("Provenance 'predicate' must be a JSON object", stmt_type=stmt_type, pred_type=pred_type)

    try:
        digest_ok, digest_alg, digest_val, digest_err = _verify_subject_digest(
            statement, artifact_path, policy.min_digest_algorithm
        )
    except (ArtifactHashError, ValueError) as exc:
        return _fail_result(str(exc), stmt_type=stmt_type, pred_type=pred_type)

    fields = _extract_v02(predicate) if pred_type == _SLSA_V02 else _extract_v1(predicate)
    builder_id: str | None = fields["builder_id"]
    build_type: str | None = fields["build_type"]
    source_repo: str | None = fields["source_repo"]
    source_ref: str | None = fields["source_ref"]
    commit_sha: str | None = fields["commit_sha"]
    has_deps: bool = bool(fields["has_dependencies"])
    has_meta: bool = bool(fields["has_invocation_metadata"])

    failures: list[str] = []
    if not digest_ok and digest_err:
        failures.append(digest_err)

    if not builder_id:
        failures.append("Missing builder.id in provenance predicate")
    elif policy.allowed_builders and builder_id not in policy.allowed_builders:
        failures.append(f"Builder ID {builder_id!r} is not in allowed_builders")
    elif not policy.allowed_builders:
        failures.append("Policy allowed_builders is empty (fail-closed)")

    if not source_repo:
        failures.append("Missing source repository URI in provenance")
    elif policy.allowed_source_repos and source_repo not in policy.allowed_source_repos:
        failures.append(f"Source repository {source_repo!r} is not in allowed_source_repos")
    elif not policy.allowed_source_repos:
        failures.append("Policy allowed_source_repos is empty (fail-closed)")

    if policy.allowed_refs:
        if not source_ref or source_ref not in policy.allowed_refs:
            failures.append(f"Source ref {source_ref!r} is not in allowed_refs")

    commit_valid = bool(commit_sha and _SHA_HEX_RE.fullmatch(commit_sha))
    if policy.require_commit_sha and not commit_valid:
        failures.append("Missing or malformed source commit SHA in provenance")

    # Compute SLSA level strictly from verifiable evidence actually present (never infer)
    achieved = 0
    if digest_ok and builder_id and build_type and source_repo:
        achieved = 1
        builder_trusted = bool(policy.allowed_builders and builder_id in policy.allowed_builders)
        repo_trusted = bool(policy.allowed_source_repos and source_repo in policy.allowed_source_repos)
        if signature_verified and builder_trusted and repo_trusted:
            achieved = 2
            ref_trusted = not policy.allowed_refs or (source_ref in policy.allowed_refs)
            if commit_valid and ref_trusted and has_deps and has_meta:
                achieved = 3

    if not signature_verified and policy.required_slsa_level >= 2:
        failures.append(
            "Cryptographic signature_verified=True is required to attest SLSA level >= 2"
        )
    if achieved < policy.required_slsa_level:
        failures.append(
            f"Achieved SLSA level {achieved} is below required level {policy.required_slsa_level}"
        )

    return ProvenanceResult(
        verified=(len(failures) == 0 and achieved >= policy.required_slsa_level),
        achieved_slsa_level=achieved,
        required_slsa_level=policy.required_slsa_level,
        statement_type=stmt_type,
        predicate_type=pred_type,
        builder_id=builder_id,
        source_repo=source_repo,
        source_ref=source_ref,
        commit_sha=commit_sha,
        digest_algorithm=digest_alg,
        subject_digest=digest_val,
        failures=tuple(failures),
    )
