"""Flag-gated G0 integration hooks connecting CLI/API entrypoints to Phase B-F modules."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from security.workflow.analyzer import AnalysisResult, SuppressedFinding, analyze_paths
from security.workflow.config import Config as WorkflowConfig
from security.workflow.constants import EVENT_SCHEMA_VERSION, TOOL_NAME, TOOL_VERSION, ExitCode
from security.workflow.finding import Finding
from security.workflow.reporter import sanitize_text
from security.workflow.rules import Action

_TEKTON_KIND_MARKER = ("kind: task", "kind: clustertask", "kind: pipeline", "kind: taskrun", "kind: pipelinerun")


def detect_ci_platform(path: Path) -> str | None:
    """Detect non-GitHub CI platform from file name/path or Tekton API marker."""
    name_lower = path.name.lower()
    norm_posix = path.as_posix().lower()
    if name_lower in {".gitlab-ci.yml", ".gitlab-ci.yaml"}:
        return "gitlab"
    if name_lower == "jenkinsfile" or name_lower.startswith("jenkinsfile.") or name_lower.endswith(".jenkinsfile"):
        return "jenkins"
    if norm_posix.endswith("/.circleci/config.yml") or norm_posix.endswith("/.circleci/config.yaml"):
        return "circleci"
    if path.is_file() and name_lower.endswith((".yml", ".yaml")):
        try:
            head = path.read_text(encoding="utf-8", errors="ignore")[:2048].lower()
        except OSError:
            return None
        if "apiversion: tekton.dev/" in head and any(m in head for m in _TEKTON_KIND_MARKER):
            return "tekton"
    return None


def _load_ci_adapters_config(policy_path: str | None) -> Any:
    from security.ci.config import CiAdaptersConfig, load_ci_config_file

    if policy_path:
        loaded = load_ci_config_file(policy_path)
        return CiAdaptersConfig(
            enabled=True,
            max_file_bytes=loaded.adapters.max_file_bytes,
            max_nodes=loaded.adapters.max_nodes,
            max_aliases=loaded.adapters.max_aliases,
            max_depth=loaded.adapters.max_depth,
            flag_unsupported_constructs=loaded.adapters.flag_unsupported_constructs,
            platforms=loaded.adapters.platforms,
        )
    return CiAdaptersConfig(enabled=True)


def run_ci_integrated_scan(
    paths: Sequence[str | Path],
    *,
    workflow_config: WorkflowConfig,
    ci_policy_path: str | None = None,
) -> AnalysisResult:
    """Scan GitHub Actions workflows and auto-detected non-GitHub CI files together."""
    from security.ci.adapters import scan_platform_file

    adapters_cfg = _load_ci_adapters_config(ci_policy_path)
    gh_targets: list[Path] = []
    findings: list[Finding] = []
    suppressed: list[SuppressedFinding] = []
    workflows_analyzed = 0

    for raw in paths:
        p = Path(raw)
        plat = detect_ci_platform(p) if p.is_file() else None
        if plat is not None:
            res = scan_platform_file(plat, p, config=adapters_cfg)
            findings.extend(res.findings)
            suppressed.extend(res.suppressed)
            workflows_analyzed += 1
        else:
            gh_targets.append(p)

    if gh_targets:
        gh_res = analyze_paths(gh_targets, config=workflow_config)
        findings.extend(gh_res.findings)
        suppressed.extend(gh_res.suppressed)
        workflows_analyzed += gh_res.workflows_analyzed

    seen: set[str] = set()
    deduped: list[Finding] = []
    for f in findings:
        fp = f.fingerprint()
        if fp not in seen:
            seen.add(fp)
            deduped.append(f)
    deduped.sort(key=lambda f: (f.sort_key(), f.fingerprint()))
    return AnalysisResult(
        findings=tuple(deduped),
        suppressed=tuple(suppressed),
        workflows_analyzed=workflows_analyzed,
    )


def format_ci_report(
    result: AnalysisResult,
    *,
    format_name: str,
    repository: str,
    baselined_fingerprints: set[str] | frozenset[str] | None = None,
) -> str:
    """Format scan results supporting both PG-WF-* and Phase F PG-{GL,JK,CC,TK}-* rules."""
    from security.ci.rules import lookup_any_rule

    base_set = baselined_fingerprints or set()
    sev_counts: dict[str, int] = defaultdict(int)
    block_count = 0
    warn_count = 0
    findings_json: list[dict[str, Any]] = []

    for f in result.findings:
        rule = lookup_any_rule(f.rule_id)
        sev_counts[rule.severity.name] += 1
        if rule.action == Action.BLOCK:
            block_count += 1
        elif rule.action == Action.WARN:
            warn_count += 1
        findings_json.append(
            {
                "rule_id": f.rule_id,
                "title": rule.title,
                "severity": rule.severity.name,
                "action": rule.action.name,
                "file": f.file,
                "line": f.line,
                "job_id": f.job_id,
                "step_name": f.step_name,
                "snippet": sanitize_text(f.snippet),
                "message": sanitize_text(f.message),
                "remediation": rule.remediation,
                "fingerprint": f.fingerprint(),
                "baselined": f.fingerprint() in base_set,
            }
        )

    if format_name == "json":
        payload = {
            "schema_version": EVENT_SCHEMA_VERSION,
            "repository": sanitize_text(repository),
            "workflows_analyzed": result.workflows_analyzed,
            "summary": {
                "total_findings": len(result.findings),
                "active_findings": sum(1 for f in result.findings if f.fingerprint() not in base_set),
                "baselined_findings": sum(1 for f in result.findings if f.fingerprint() in base_set),
                "suppressed_findings": len(result.suppressed),
                "block_count": block_count,
                "warn_count": warn_count,
                "by_severity": dict(sev_counts),
            },
            "findings": findings_json,
        }
        return json.dumps(payload, indent=2)

    lines = [
        f"{TOOL_NAME} CI Security Report for '{sanitize_text(repository)}' (v{TOOL_VERSION})",
        "=" * 60,
        f"Files analyzed: {result.workflows_analyzed} | Findings: {len(result.findings)} (block={block_count}, warn={warn_count})",
    ]
    for item in findings_json:
        lines.append(
            f"  [{item['severity']}] ({item['action']}) {item['rule_id']} "
            f"{item['file']}:{item['line'] or 1} - {item['message']}"
        )
    return "\n".join(lines)


def compute_ci_exit_code(
    result: AnalysisResult,
    *,
    fail_on: str | None = None,
    baselined_fingerprints: set[str] | frozenset[str] | None = None,
) -> int:
    """Compute exit code across PG-WF-* and Phase F rule IDs."""
    from security.ci.rules import lookup_any_rule

    threshold = (fail_on or "block").lower()
    if threshold == "never":
        return ExitCode.SUCCESS
    base_set = baselined_fingerprints or set()
    active = [f for f in result.findings if f.fingerprint() not in base_set]
    has_block = False
    has_warn = False
    for f in active:
        action = lookup_any_rule(f.rule_id).action
        if action == Action.BLOCK:
            has_block = True
            break
        if action == Action.WARN:
            has_warn = True
    if has_block:
        return ExitCode.BLOCK
    if has_warn and threshold == "warn":
        return ExitCode.WARN
    return ExitCode.SUCCESS


def trigger_response_if_enabled(
    result: AnalysisResult,
    *,
    repository: str,
    response_policy_path: str | None = None,
) -> list[dict[str, Any]]:
    """Optionally invoke Phase B ResponseEngine (dry_run=True default) for blocking findings."""
    from security.ci.rules import lookup_any_rule
    from security.response.config import ResponsePolicyConfig, load_policy_file
    from security.response.engine import ResponseEngine
    from security.response.models import ActionKind, ResponseContext

    if response_policy_path:
        cfg = load_policy_file(response_policy_path)
    else:
        cfg = ResponsePolicyConfig(
            enabled=True,
            dry_run=True,
            allowed_repositories=(repository,),
            severity_actions={
                "CRITICAL": (ActionKind.CANCEL_RUN,),
                "HIGH": (ActionKind.CANCEL_RUN,),
            },
        )

    if not cfg.enabled:
        return []

    if not cfg.dry_run and not cfg.evidence_dir.strip():
        raise ValueError(
            "Response policy with dry_run=false requires a configured evidence_dir (fail-closed)"
        )

    block_contexts: list[ResponseContext] = []
    for f in result.findings:
        rule = lookup_any_rule(f.rule_id)
        if rule.action == Action.BLOCK:
            block_contexts.append(
                ResponseContext(
                    event_id=f.fingerprint()[:24],
                    repository=repository,
                    severity=rule.severity.name,
                    pipeline_id=f.job_id,
                    workflow_path=f.file,
                )
            )
    if not block_contexts:
        return []

    engine = ResponseEngine(config=cfg)
    outcomes = engine.handle_event(block_contexts[0])
    return [
        {
            "action": o.action.value,
            "outcome": o.outcome.value,
            "dry_run": o.dry_run,
            "idempotency_key": o.idempotency_key,
            "message": o.message,
        }
        for o in outcomes
    ]


def verify_artifact_integrity_hook(
    *,
    artifact_path: str,
    signature_path: str | None = None,
    signer_backend: str = "ed25519",
    public_key_path: str | None = None,
    provenance_path: str | None = None,
    policy_path: str | None = None,
) -> dict[str, Any]:
    """Run optional Phase D signature & SLSA provenance checks for artifact_cli verify."""
    from security.artifacts.integrity.config import (
        ArtifactIntegrityConfig,
        CosignConfig,
        Ed25519Config,
        ProvenancePolicyConfig,
        load_integrity_config_file,
    )
    from security.artifacts.integrity.models import Signer
    from security.artifacts.integrity.provenance import verify_provenance
    from security.artifacts.integrity.signing import CosignSigner, LocalEd25519Signer

    resolved_pub_key = (
        public_key_path
        if public_key_path is not None
        else os.getenv("PIPELINEGUARD_ED25519_PUBLIC_KEY", "")
    )
    if policy_path:
        policy = load_integrity_config_file(policy_path)
    else:
        policy = ArtifactIntegrityConfig(
            enabled=True,
            cosign=CosignConfig(enabled=(signer_backend == "cosign")),
            ed25519=Ed25519Config(
                enabled=(signer_backend != "cosign"),
                public_key_path=resolved_pub_key,
            ),
            provenance=ProvenancePolicyConfig(enabled=bool(provenance_path)),
        )

    details: dict[str, Any] = {"ok": True}
    sig_verified = False

    if signature_path:
        signer: Signer = (
            CosignSigner(policy.cosign)
            if signer_backend == "cosign"
            else LocalEd25519Signer(policy.ed25519)
        )
        sig_res = signer.verify(Path(artifact_path), Path(signature_path))
        sig_verified = sig_res.verified
        details["signature"] = {
            "verified": sig_res.verified,
            "backend": sig_res.backend,
            "message": sig_res.message,
        }
        if not sig_res.verified:
            details["ok"] = False

    if provenance_path:
        prov_res = verify_provenance(
            Path(artifact_path),
            Path(provenance_path),
            policy.provenance,
            signature_verified=sig_verified,
        )
        details["provenance"] = {
            "verified": prov_res.verified,
            "achieved_slsa_level": prov_res.achieved_slsa_level,
            "failures": list(prov_res.failures),
        }
        if not prov_res.verified:
            details["ok"] = False

    return details
