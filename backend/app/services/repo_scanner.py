"""In-memory repository CI workflow & secret scanner with rescan dedupe and run scoring."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, cast
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.integrations import sanitize_code_snippet
from app.models.audit_log import AuditLog
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.models.security_event import SecurityEvent
from app.services.github_client import (
    WORKFLOW_EXT_RE,
    GitHubClientError,
    bounded_json_get,
    encode_repo_segments,
    enforce_rate_limit,
    format_github_access_error,
    get_github_token,
    is_rate_limit_error,
    make_github_client,
    parse_github_repo_url,
    validate_upstream_base_url,
)
from security.ci.adapters import scan_platform_text
from security.ci.config import CiAdaptersConfig
from security.ci.rules import lookup_any_rule
from security.secrets.protection.config import LogScannerConfig
from security.secrets.protection.log_scanner import LogEnvScanner
from security.secrets.protection.redact import redact_secret_text
from security.workflow.analyzer import analyze_workflow
from security.workflow.finding import Finding
from security.workflow.models import Workflow
from security.workflow.parser import parse_workflow_text
from security.workflow.risk import calculate_risk

logger = logging.getLogger("pipelineguard.scanner")

_SCAN_RATE_BUCKETS: dict[str, deque[float]] = {}
_BATCH_SCAN_RATE_BUCKETS: dict[str, deque[float]] = {}
_CONNECT_RATE_BUCKETS: dict[str, deque[float]] = {}
_PIPELINE_COOLDOWN: dict[str, float] = {}
_SCAN_TRANSPORT_OVERRIDE: httpx.BaseTransport | None = None
_INFLIGHT_SCAN_LOCK = threading.Lock()
_INFLIGHT_PIPELINES: set[str] = set()


def is_pipeline_scan_inflight(pipeline_id: str) -> bool:
    """Return True if a scan worker currently holds the single-flight lock for pipeline_id."""
    with _INFLIGHT_SCAN_LOCK:
        return pipeline_id in _INFLIGHT_PIPELINES


def enforce_scan_concurrency_limit(settings: Settings) -> None:
    """Reject new scan triggers when global concurrent scan capacity is reached."""
    with _INFLIGHT_SCAN_LOCK:
        if len(_INFLIGHT_PIPELINES) >= settings.scan_max_concurrent:
            raise HTTPException(
                status_code=429,
                detail="Maximum concurrent scans reached; please retry shortly",
                headers={"Retry-After": "15"},
            )


def get_scan_transport_for_tests() -> httpx.BaseTransport | None:
    """Return configured test transport override for GitHub scan requests."""
    return _SCAN_TRANSPORT_OVERRIDE

_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")

_SUPPORTED_ROOT_CI_FILES: tuple[tuple[str, str], ...] = (
    (".gitlab-ci.yml", "gitlab"),
    ("Jenkinsfile", "jenkins"),
    (".circleci/config.yml", "circleci"),
)

_SEVERITY_RISK_DEFAULT: dict[str, int] = {
    "CRITICAL": 95,
    "HIGH": 75,
    "MEDIUM": 55,
    "LOW": 30,
    "INFO": 10,
}

_SEVERITY_WEIGHT: dict[str, float] = {
    "CRITICAL": 40.0,
    "HIGH": 25.0,
    "MEDIUM": 15.0,
    "LOW": 6.0,
    "INFO": 2.0,
}

_CONFIDENCE_MULT: dict[str, float] = {
    "HIGH": 1.0,
    "MEDIUM": 0.8,
    "LOW": 0.5,
}


@dataclass(frozen=True)
class FetchedCiFile:
    """Bounded UTF-8 CI configuration file fetched in memory."""

    path: str
    platform: str
    content: str


@dataclass(frozen=True)
class ScanCandidate:
    """Normalized finding candidate ready for (pipeline_id, fingerprint) reconciliation."""

    fingerprint: str
    source: str
    event_type: str
    severity: str
    risk_score: int
    description: str
    file_path: str
    line_number: int | None
    code_snippet: str | None
    commit_sha: str
    raw_finding: Finding | None = None


def set_scan_transport_for_tests(transport: httpx.BaseTransport | None) -> None:
    """Test hook allowing httpx.MockTransport injection without global patching."""
    global _SCAN_TRANSPORT_OVERRIDE
    _SCAN_TRANSPORT_OVERRIDE = transport


def reset_scan_rate_limit_for_tests() -> None:
    """Clear per-actor scan trigger rate-limit buckets for test isolation."""
    _SCAN_RATE_BUCKETS.clear()
    _BATCH_SCAN_RATE_BUCKETS.clear()
    _CONNECT_RATE_BUCKETS.clear()
    _PIPELINE_COOLDOWN.clear()


def enforce_public_connect_rate_limit(actor: str, settings: Settings) -> None:
    """Apply per-IP rate limit to public repository connection requests."""
    enforce_rate_limit(
        _CONNECT_RATE_BUCKETS,
        actor,
        settings.public_connect_rate_limit_per_min,
        detail="Repository connection rate limit exceeded; please retry shortly",
    )


def enforce_pipeline_cooldown(pipeline_id: str, settings: Settings) -> None:
    """Prevent rapid repeated scans of the same pipeline by public callers."""
    cooldown = settings.scan_cooldown_seconds
    if cooldown <= 0:
        return
    now = time.monotonic()
    with _INFLIGHT_SCAN_LOCK:
        if len(_PIPELINE_COOLDOWN) >= 10_000 and pipeline_id not in _PIPELINE_COOLDOWN:
            cutoff = now - cooldown
            stale = [k for k, ts in _PIPELINE_COOLDOWN.items() if ts <= cutoff]
            for k in stale:
                del _PIPELINE_COOLDOWN[k]
        last = _PIPELINE_COOLDOWN.get(pipeline_id)
        if last is not None and (now - last) < cooldown:
            retry_after = max(1, int(cooldown - (now - last)) + 1)
            raise HTTPException(
                status_code=429,
                detail="This repository was just scanned; wait before rescanning",
                headers={"Retry-After": str(retry_after)},
            )
        _PIPELINE_COOLDOWN[pipeline_id] = now


def enforce_scan_rate_limit(actor: str, settings: Settings) -> None:
    """Apply configured per-minute rate limit to manual scan requests."""
    enforce_rate_limit(
        _SCAN_RATE_BUCKETS,
        actor,
        settings.scan_rate_limit_per_min,
        detail="Scan trigger rate limit exceeded",
    )


def enforce_batch_scan_rate_limit(actor: str, settings: Settings) -> None:
    """Apply cooldown limiting on Scan All batch triggers."""
    limit = max(1, min(3, settings.scan_rate_limit_per_min))
    enforce_rate_limit(
        _BATCH_SCAN_RATE_BUCKETS,
        actor,
        limit,
        detail="Batch scan trigger rate limit exceeded; wait before re-running Scan All",
    )


def _decode_contents_payload(payload: Any, *, file_path: str, max_bytes: int) -> str:
    if isinstance(payload, dict) and payload.get("type") in {None, "file"}:
        if "size" in payload and isinstance(payload["size"], int) and payload["size"] > max_bytes:
            raise GitHubClientError(502, f"CI file '{file_path}' exceeds maximum size limit")
        encoding = str(payload.get("encoding") or "").lower()
        raw_content = payload.get("content")
        if encoding == "base64" and isinstance(raw_content, str):
            raw_bytes = base64.b64decode(raw_content.encode("ascii"), validate=False)
            if len(raw_bytes) > max_bytes:
                raise GitHubClientError(502, f"CI file '{file_path}' exceeds maximum decoded size limit")
            return raw_bytes.decode("utf-8", errors="replace")
        if isinstance(raw_content, str):
            encoded = raw_content.encode("utf-8", errors="replace")
            if len(encoded) > max_bytes:
                raise GitHubClientError(502, f"CI file '{file_path}' exceeds maximum size limit")
            return raw_content
    raise GitHubClientError(502, f"Unexpected GitHub contents payload for '{file_path}'")


def _resolve_branch_sha(
    client: httpx.Client,
    *,
    safe_owner: str,
    safe_repo: str,
    branch: str,
    settings: Settings,
    has_token: bool,
) -> str:
    safe_branch = quote(branch, safe="")
    status_code, branch_json, headers = bounded_json_get(
        client,
        f"/repos/{safe_owner}/{safe_repo}/branches/{safe_branch}",
        max_bytes=settings.github_proxy_max_bytes,
        has_token=has_token,
    )
    if status_code == 200 and isinstance(branch_json, dict):
        sha = str((branch_json.get("commit") or {}).get("sha") or "").strip()
        if _SHA_RE.fullmatch(sha):
            return sha

    if status_code in {401, 403}:
        raise GitHubClientError(
            status_code,
            format_github_access_error(status_code, headers=headers, has_token=has_token, context=f"branch '{branch}'"),
        )

    # Fallback: allow tag / SHA ref resolution via /commits/{ref}
    commit_status, commit_json, c_headers = bounded_json_get(
        client,
        f"/repos/{safe_owner}/{safe_repo}/commits/{safe_branch}",
        max_bytes=settings.github_proxy_max_bytes,
        has_token=has_token,
    )
    if commit_status == 200 and isinstance(commit_json, dict):
        sha = str(commit_json.get("sha") or "").strip()
        if _SHA_RE.fullmatch(sha):
            return sha
    if commit_status in {401, 403, 404}:
        raise GitHubClientError(
            commit_status,
            format_github_access_error(
                commit_status,
                headers=c_headers,
                has_token=has_token,
                context=f"branch or ref '{branch}'",
            ),
        )
    raise GitHubClientError(502, f"Unable to resolve branch '{branch}' to a valid commit SHA")


def fetch_repository_ci_files(
    pipeline: Pipeline,
    settings: Settings,
    *,
    transport_override: httpx.BaseTransport | None = None,
) -> tuple[str, list[FetchedCiFile]]:
    """Fetch repository workflow & CI config files strictly in memory via GitHub REST API."""
    parsed = parse_github_repo_url(cast(str | None, pipeline.repository), settings)
    if parsed is None:
        raise GitHubClientError(400, "Repository URL is missing or is not an allowlisted GitHub repository")
    owner, repo = parsed
    base_url = validate_upstream_base_url(settings)
    has_token = bool(get_github_token(settings))
    safe_owner, safe_repo = encode_repo_segments(owner, repo)
    active_transport = transport_override if transport_override is not None else _SCAN_TRANSPORT_OVERRIDE

    fetched: list[FetchedCiFile] = []
    total_bytes = 0
    max_file_bytes = settings.scan_max_file_bytes
    max_total_bytes = settings.scan_max_total_bytes
    max_files = settings.scan_max_files

    try:
        with make_github_client(
            settings,
            base_url=base_url,
            transport_override=active_transport,
            user_agent="PipelineGuard-Scanner/1.0",
        ) as client:
            repo_status, repo_json, repo_headers = bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}",
                max_bytes=settings.github_proxy_max_bytes,
                has_token=has_token,
            )
            if repo_status in {401, 403, 404} or not isinstance(repo_json, dict):
                raise GitHubClientError(
                    repo_status,
                    format_github_access_error(
                        repo_status,
                        headers=repo_headers,
                        has_token=has_token,
                        context=f"repository '{owner}/{repo}'",
                    ),
                )
            if repo_json.get("private") is not False:
                raise GitHubClientError(403, "Only public GitHub repositories are supported")
            scan_deadline = time.monotonic() + settings.scan_timeout_seconds
            branch = (cast(str | None, pipeline.branch) or "").strip() or str(repo_json.get("default_branch") or "main").strip()
            commit_sha = _resolve_branch_sha(
                client,
                safe_owner=safe_owner,
                safe_repo=safe_repo,
                branch=branch,
                settings=settings,
                has_token=has_token,
            )
            safe_sha = quote(commit_sha, safe="")

            # 1. Fetch .github/workflows/*.yml|yaml at pinned commit SHA
            wf_status, wf_list_json, wf_headers = bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}/contents/.github/workflows?ref={safe_sha}",
                max_bytes=settings.github_proxy_max_bytes,
                has_token=has_token,
            )
            if wf_status in {401, 403}:
                raise GitHubClientError(
                    wf_status,
                    format_github_access_error(wf_status, headers=wf_headers, has_token=has_token, context="workflows"),
                )
            wf_paths: list[str] = []
            if wf_status == 200 and isinstance(wf_list_json, list):
                for item in sorted(
                    (i for i in wf_list_json if isinstance(i, dict)),
                    key=lambda d: str(d.get("name") or ""),
                ):
                    if item.get("type") != "file":
                        continue
                    name = str(item.get("name") or "").strip()
                    if not name or "/" in name or "\\" in name or ".." in name:
                        continue
                    if WORKFLOW_EXT_RE.search(name):
                        wf_paths.append(f".github/workflows/{name}")

            for rel_path in wf_paths:
                if time.monotonic() > scan_deadline:
                    raise GitHubClientError(504, "Repository scan exceeded maximum execution time")
                if len(fetched) >= max_files:
                    break
                quoted_path = "/".join(quote(seg, safe="") for seg in rel_path.split("/"))
                f_status, f_json, f_headers = bounded_json_get(
                    client,
                    f"/repos/{safe_owner}/{safe_repo}/contents/{quoted_path}?ref={safe_sha}",
                    max_bytes=max(settings.github_proxy_max_bytes, max_file_bytes * 2),
                    has_token=has_token,
                )
                if f_status in {401, 403}:
                    raise GitHubClientError(
                        f_status,
                        format_github_access_error(f_status, headers=f_headers, has_token=has_token, context=rel_path),
                    )
                if f_status == 404 or f_json is None:
                    continue
                content = _decode_contents_payload(f_json, file_path=rel_path, max_bytes=max_file_bytes)
                byte_len = len(content.encode("utf-8", errors="replace"))
                if total_bytes + byte_len > max_total_bytes:
                    raise GitHubClientError(502, "Repository CI files exceed total scan byte budget")
                total_bytes += byte_len
                fetched.append(FetchedCiFile(path=rel_path, platform="github", content=content))

            # 2. Check supported Phase F CI files at pinned commit SHA within budget
            for rel_path, platform in _SUPPORTED_ROOT_CI_FILES:
                if time.monotonic() > scan_deadline:
                    raise GitHubClientError(504, "Repository scan exceeded maximum execution time")
                if len(fetched) >= max_files:
                    break
                quoted_path = "/".join(quote(seg, safe="") for seg in rel_path.split("/"))
                c_status, c_json, c_headers = bounded_json_get(
                    client,
                    f"/repos/{safe_owner}/{safe_repo}/contents/{quoted_path}?ref={safe_sha}",
                    max_bytes=max(settings.github_proxy_max_bytes, max_file_bytes * 2),
                    has_token=has_token,
                )
                if c_status in {401, 403}:
                    raise GitHubClientError(
                        c_status,
                        format_github_access_error(c_status, headers=c_headers, has_token=has_token, context=rel_path),
                    )
                if c_status == 404 or c_json is None:
                    continue
                if isinstance(c_json, list):
                    continue
                content = _decode_contents_payload(c_json, file_path=rel_path, max_bytes=max_file_bytes)
                byte_len = len(content.encode("utf-8", errors="replace"))
                if total_bytes + byte_len > max_total_bytes:
                    raise GitHubClientError(502, "Repository CI files exceed total scan byte budget")
                total_bytes += byte_len
                fetched.append(FetchedCiFile(path=rel_path, platform=platform, content=content))
    except httpx.TimeoutException as exc:
        raise GitHubClientError(504, "Upstream GitHub API timed out during repository scan") from exc
    except httpx.HTTPError as exc:
        raise GitHubClientError(502, "Upstream GitHub API connection failed during repository scan") from exc

    return commit_sha, fetched


def _line_from_content(lines: list[str], line_num: int | None) -> str | None:
    if line_num is None or line_num < 1 or line_num > len(lines):
        return None
    return lines[line_num - 1].strip()


def _resolve_line_number(lines: list[str], line_num: int | None, snippet: str | None) -> int | None:
    if line_num is not None and line_num >= 1:
        return line_num
    if not snippet:
        return None
    first = snippet.strip().splitlines()[0].strip() if snippet.strip() else ""
    if len(first) < 4:
        return None
    for idx, text_line in enumerate(lines, start=1):
        if first in text_line:
            return idx
    return None


def _finding_risk_score(severity: str, confidence: str) -> int:
    base = _SEVERITY_RISK_DEFAULT.get(severity.upper(), 50)
    if confidence == "LOW":
        return max(10, int(round(base * 0.75)))
    if confidence == "MEDIUM":
        return max(15, int(round(base * 0.9)))
    return base


def _secret_fingerprint(
    pipeline_id: str,
    rule_id: str,
    file_path: str,
    line_num: int | None,
    scanner_fp: str,
    settings: Settings,
) -> str:
    salt_material = settings.jwt_secret or f"pipeline:{pipeline_id}"
    key = hashlib.sha256(f"pg-secret-fp:{salt_material}".encode("utf-8")).digest()
    msg = f"{pipeline_id}\x00{rule_id}\x00{file_path.lower()}\x00{line_num or 0}\x00{scanner_fp}".encode("utf-8")
    return "sec:" + hmac.new(key, msg, hashlib.sha256).hexdigest()


def _compute_combined_risk(
    wf_findings: list[Finding],
    wf_objects: list[Workflow],
    extra_candidates: list[ScanCandidate],
) -> int:
    """Compute overall 0-100 risk score combining deterministic calculate_risk and CI/secret hits."""
    if not wf_findings and not extra_candidates:
        return 0

    wf_score = 0
    if wf_findings:
        triggers: set[str] = set()
        for wf in wf_objects:
            if isinstance(wf.on, str):
                triggers.add(wf.on)
            elif isinstance(wf.on, (list, tuple)):
                triggers.update(str(t) for t in wf.on)
            elif isinstance(wf.on, dict):
                triggers.update(str(k) for k in wf.on)
        wf_score = calculate_risk(wf_findings, triggers=triggers).score

    if not extra_candidates:
        return wf_score

    weights = [_SEVERITY_WEIGHT.get(c.severity.upper(), 10.0) for c in extra_candidates]
    extra_base = min(max(weights), 40.0) + min(0.6 * sum(weights), 40.0)
    extra_score = min(100, max(0, round(extra_base)))
    # Ensure secret findings (CRITICAL) push score across the 70-point gate clearly
    if any(c.source == "secrets" and c.severity.upper() in {"CRITICAL", "HIGH"} for c in extra_candidates):
        extra_score = max(extra_score, 85 if any(c.severity == "CRITICAL" for c in extra_candidates) else 72)
    return min(100, max(wf_score, extra_score))


def _scan_files_in_memory(
    pipeline_id: str,
    commit_sha: str,
    files: list[FetchedCiFile],
    settings: Settings,
) -> tuple[list[ScanCandidate], int]:
    """Run workflow, Phase F CI adapters, and Phase E LogEnvScanner in memory (never write/exec)."""
    candidates_by_fp: dict[str, ScanCandidate] = {}
    wf_findings: list[Finding] = []
    wf_objects: list[Workflow] = []
    extra_candidates: list[ScanCandidate] = []

    salt_env_name = "PIPELINEGUARD_FINGERPRINT_SALT"  # nosec B105 - env var name, not a credential
    secret_scanner = LogEnvScanner(
        config=LogScannerConfig(
            enabled=True,
            preview_mode="masked",
            fingerprint_salt_env_var=salt_env_name,
        ),
        repository=pipeline_id,
    )
    if settings.jwt_secret:
        # Derive deterministic HMAC salt per instance when explicit salt env is unset
        secret_scanner._salt = hashlib.sha256(  # noqa: SLF001
            f"pg-scan-salt:{settings.jwt_secret}".encode("utf-8")
        ).digest()
    else:
        secret_scanner._salt = hashlib.sha256(  # noqa: SLF001
            f"pg-scan-salt:{pipeline_id}".encode("utf-8")
        ).digest()

    ci_cfg = CiAdaptersConfig(enabled=True, max_file_bytes=settings.scan_max_file_bytes)

    for item in files:
        text = item.content.replace("\r\n", "\n")
        lines = text.splitlines()

        if item.platform == "github":
            pr = parse_workflow_text(text, path=item.path)
            if pr.workflow is not None:
                wf_objects.append(pr.workflow)
            file_findings = list(analyze_workflow(pr).findings)
        else:
            platform_res = scan_platform_text(item.platform, text, item.path, config=ci_cfg)
            file_findings = list(platform_res.findings)

        for f in file_findings:
            rule_meta = lookup_any_rule(f.rule_id)
            sev = rule_meta.severity.value if rule_meta else "MEDIUM"
            fp = f.fingerprint()
            resolved_line = _resolve_line_number(lines, f.line, f.snippet)
            raw_line = _line_from_content(lines, resolved_line)
            snippet = sanitize_code_snippet(f.snippet or raw_line)
            cand = ScanCandidate(
                fingerprint=fp,
                source="workflow" if item.platform == "github" else "ci-adapter",
                event_type=f.rule_id,
                severity=sev,
                risk_score=_finding_risk_score(sev, f.confidence),
                description=redact_secret_text(f.message),
                file_path=item.path,
                line_number=resolved_line,
                code_snippet=snippet,
                commit_sha=commit_sha,
                raw_finding=f,
            )
            if f.rule_id.startswith("PG-WF-"):
                wf_findings.append(f)
            else:
                extra_candidates.append(cand)
            if fp not in candidates_by_fp:
                candidates_by_fp[fp] = cand

        secret_records = secret_scanner.scan_stream(
            text.splitlines(keepends=True),
            source_name=item.path,
        )
        for srec in secret_records:
            fp = _secret_fingerprint(
                pipeline_id,
                srec.rule_id,
                item.path,
                srec.line,
                srec.fingerprint,
                settings,
            )
            raw_line = _line_from_content(lines, srec.line)
            safe_line = sanitize_code_snippet(raw_line or srec.preview or f"{srec.rule_id} match")
            cand = ScanCandidate(
                fingerprint=fp,
                source="secrets",
                event_type=srec.rule_id,
                severity=srec.severity.upper(),
                risk_score=_finding_risk_score(srec.severity, "HIGH"),
                description=f"Potential credential ({srec.rule_id}) detected at {item.path}"
                + (f" line {srec.line}" if srec.line else ""),
                file_path=item.path,
                line_number=srec.line,
                code_snippet=safe_line,
                commit_sha=commit_sha,
            )
            extra_candidates.append(cand)
            if fp not in candidates_by_fp:
                candidates_by_fp[fp] = cand

    run_risk_score = _compute_combined_risk(wf_findings, wf_objects, extra_candidates)
    return list(candidates_by_fp.values()), run_risk_score


def _has_human_triage(db: Session, event_id: str) -> bool:
    row = (
        db.query(AuditLog.id)
        .filter(
            AuditLog.event_id == event_id,
            ~AuditLog.actor.in_(("scanner", "system")),
        )
        .first()
    )
    return row is not None


def reconcile_scan_results(
    db: Session,
    pipeline: Pipeline,
    *,
    commit_sha: str,
    files_scanned: int,
    candidates: list[ScanCandidate],
    run_risk_score: int,
    started_at: datetime,
    branch: str,
) -> PipelineRun:
    """Reconcile findings by (pipeline_id, fingerprint), preserving human decisions, and record run."""
    pipeline_id_str = str(pipeline.pipeline_id)
    now = datetime.now(timezone.utc)
    existing_events = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.pipeline_id == pipeline_id_str)
        .all()
    )
    existing_by_fp: dict[str, SecurityEvent] = {
        str(evt.fingerprint): evt for evt in existing_events if evt.fingerprint
    }

    seen_fps: set[str] = set()
    short_sha = commit_sha[:12]

    for cand in candidates:
        seen_fps.add(cand.fingerprint)
        if cand.fingerprint in existing_by_fp:
            evt_obj: Any = existing_by_fp[cand.fingerprint]
            evt_obj.file_path = cand.file_path
            evt_obj.line_number = cand.line_number
            evt_obj.code_snippet = cand.code_snippet
            evt_obj.commit_sha = cand.commit_sha
            evt_obj.description = cand.description
            evt_obj.severity = cand.severity
            evt_obj.risk_score = cand.risk_score
            evt_obj.timestamp = now
            # Preserve any status ever set by a human operator; re-open only previously scanner-resolved findings
            if evt_obj.status == "RESOLVED" and not _has_human_triage(db, str(evt_obj.event_id)):
                evt_obj.status = "OPEN"
                db.add(
                    AuditLog(
                        event_id=evt_obj.event_id,
                        previous_status="RESOLVED",
                        new_status="OPEN",
                        actor="scanner",
                        reason=f"re-detected in scan {short_sha}",
                        is_demo=bool(pipeline.is_demo),
                    )
                )
        else:
            event_id = f"EVT-PG-{uuid.uuid4().hex[:10].upper()}"
            db.add(
                SecurityEvent(
                    event_id=event_id,
                    pipeline_id=pipeline_id_str,
                    source=cand.source,
                    event_type=cand.event_type,
                    severity=cand.severity,
                    risk_score=cand.risk_score,
                    status="OPEN",
                    description=cand.description,
                    file_path=cand.file_path,
                    line_number=cand.line_number,
                    code_snippet=cand.code_snippet,
                    fingerprint=cand.fingerprint,
                    commit_sha=cand.commit_sha,
                    is_demo=bool(pipeline.is_demo),
                    timestamp=now,
                )
            )

    # Resolve previously OPEN scan-tracked findings no longer present (unless human-triaged)
    for raw_evt in existing_events:
        evt_any: Any = raw_evt
        if not evt_any.fingerprint or str(evt_any.fingerprint) in seen_fps:
            continue
        if evt_any.status != "OPEN":
            continue
        if _has_human_triage(db, str(evt_any.event_id)):
            continue
        prev = str(evt_any.status)
        evt_any.status = "RESOLVED"
        db.add(
            AuditLog(
                event_id=evt_any.event_id,
                previous_status=prev,
                new_status="RESOLVED",
                actor="scanner",
                reason=f"not found in scan {short_sha}",
                is_demo=bool(pipeline.is_demo),
            )
        )

    run_status = "FAILED" if run_risk_score >= 70 else "SUCCESS"
    run = PipelineRun(
        run_id=f"scan-{commit_sha[:8]}-{uuid.uuid4().hex[:6]}",
        pipeline_id=pipeline.id,
        branch=branch,
        status=run_status,
        risk_score=run_risk_score,
        is_demo=bool(pipeline.is_demo),
        started_at=started_at,
        completed_at=now,
    )
    db.add(run)

    pipe_any: Any = pipeline
    pipe_any.last_scan_status = "done"
    pipe_any.last_scan_at = now
    pipe_any.last_scan_ref = commit_sha
    pipe_any.last_scan_files = files_scanned
    pipe_any.last_scan_error = "No CI files found" if files_scanned == 0 else None
    return run


def run_pipeline_scan_sync(
    db: Session,
    pipeline_id: str,
    *,
    settings: Settings | None = None,
    transport_override: httpx.BaseTransport | None = None,
) -> Pipeline | None:
    """Execute a full scan synchronously on an open DB session."""
    cfg = settings or get_settings()
    with _INFLIGHT_SCAN_LOCK:
        if pipeline_id in _INFLIGHT_PIPELINES:
            logger.info("pipeline_scan_skipped_inflight", extra={"pipeline_id": pipeline_id})
            return db.query(Pipeline).filter(Pipeline.pipeline_id == pipeline_id).first()
        _INFLIGHT_PIPELINES.add(pipeline_id)

    try:
        pipeline = db.query(Pipeline).filter(Pipeline.pipeline_id == pipeline_id).first()
        if pipeline is None:
            return None

        started_at = datetime.now(timezone.utc)
        pipe_any: Any = pipeline
        pipe_any.last_scan_status = "running"
        pipe_any.last_scan_error = None
        pipe_any.last_scan_at = started_at
        db.commit()
        db.refresh(pipeline)

        try:
            commit_sha, fetched = fetch_repository_ci_files(
                pipeline,
                cfg,
                transport_override=transport_override,
            )
            branch = (cast(str | None, pipeline.branch) or "main").strip() or "main"
            if not fetched:
                reconcile_scan_results(
                    db,
                    pipeline,
                    commit_sha=commit_sha,
                    files_scanned=0,
                    candidates=[],
                    run_risk_score=0,
                    started_at=started_at,
                    branch=branch,
                )
            else:
                candidates, risk_score = _scan_files_in_memory(
                    str(pipeline.pipeline_id),
                    commit_sha,
                    fetched,
                    cfg,
                )
                reconcile_scan_results(
                    db,
                    pipeline,
                    commit_sha=commit_sha,
                    files_scanned=len(fetched),
                    candidates=candidates,
                    run_risk_score=risk_score,
                    started_at=started_at,
                    branch=branch,
                )
            db.commit()
            db.refresh(pipeline)
            logger.info(
                "pipeline_scan_completed",
                extra={
                    "pipeline_id": pipeline.pipeline_id,
                    "files": pipeline.last_scan_files,
                    "status": pipeline.last_scan_status,
                },
            )
            return pipeline
        except Exception as exc:
            db.rollback()
            failed_pipe = db.query(Pipeline).filter(Pipeline.pipeline_id == pipeline_id).first()
            if failed_pipe is None:
                return None
            err_text = exc.message if isinstance(exc, GitHubClientError) else str(exc)
            safe_err = redact_secret_text(err_text).strip()[:500] or "Repository scan failed"
            failed_any: Any = failed_pipe
            failed_any.last_scan_status = "failed"
            failed_any.last_scan_error = safe_err
            failed_any.last_scan_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(failed_pipe)
            logger.warning("pipeline_scan_failed")
            return failed_pipe
    finally:
        with _INFLIGHT_SCAN_LOCK:
            _INFLIGHT_PIPELINES.discard(pipeline_id)


def recover_stale_pipeline_scans(db: Session) -> int:
    """Mark any scans left queued/running across a server restart as failed so they can rescan."""
    stale = (
        db.query(Pipeline)
        .filter(Pipeline.last_scan_status.in_(("queued", "running")))
        .all()
    )
    if not stale:
        return 0
    now = datetime.now(timezone.utc)
    for item in stale:
        pipe_any: Any = item
        pipe_any.last_scan_status = "failed"
        pipe_any.last_scan_error = "Scan interrupted by restart. Click Rescan to run again."
        pipe_any.last_scan_at = now
    db.commit()
    logger.warning("stale_pipeline_scans_recovered", extra={"count": len(stale)})
    return len(stale)


def execute_pipeline_scan_task(
    db_opener: Callable[[], tuple[Session, Any | None]],
    db_closer: Callable[[Session, Any | None], None],
    pipeline_id: str,
) -> None:
    """FastAPI BackgroundTasks entrypoint resolving its own DB session safely."""
    db, gen = db_opener()
    try:
        run_pipeline_scan_sync(db, pipeline_id)
    finally:
        db_closer(db, gen)


def scan_all_pipelines_sync(
    db: Session,
    pipeline_ids: list[str],
    *,
    settings: Settings | None = None,
    transport_override: httpx.BaseTransport | None = None,
    delay_seconds: float | None = None,
) -> dict[str, Any]:
    """Scan queued pipelines sequentially with a delay, stopping cleanly on GitHub HTTP 429."""
    cfg = settings or get_settings()
    pause = cfg.scan_all_delay_seconds if delay_seconds is None else max(0.0, float(delay_seconds))
    scanned = 0
    failed = 0
    stopped_at: str | None = None
    remaining_failed = 0

    for idx, pid in enumerate(pipeline_ids):
        if idx > 0 and pause > 0:
            time.sleep(pause)
        result = run_pipeline_scan_sync(
            db,
            pid,
            settings=cfg,
            transport_override=transport_override,
        )
        if result is None:
            continue
        status_val = str(cast(str | None, result.last_scan_status) or "")
        err_val = str(cast(str | None, result.last_scan_error) or "")
        if status_val == "done":
            scanned += 1
            continue
        failed += 1
        if is_rate_limit_error(None, err_val):
            stopped_at = pid
            now = datetime.now(timezone.utc)
            stop_msg = (
                "Stopped Scan All cleanly after GitHub API rate limit (HTTP 429). "
                "Configure a fine-grained read-only GITHUB_TOKEN or retry later."
            )
            rem_ids = pipeline_ids[idx + 1 :]
            if rem_ids:
                pending_rows = (
                    db.query(Pipeline)
                    .filter(
                        Pipeline.pipeline_id.in_(rem_ids),
                        Pipeline.last_scan_status.in_(("queued", "running")),
                    )
                    .all()
                )
                for row in pending_rows:
                    row_any: Any = row
                    row_any.last_scan_status = "failed"
                    row_any.last_scan_error = stop_msg
                    row_any.last_scan_at = now
                    remaining_failed += 1
                db.commit()
            logger.warning("pipeline_scan_all_stopped_rate_limit", extra={"stopped_at": pid, "remaining": remaining_failed})
            break

    return {
        "scanned": scanned,
        "failed": failed,
        "stopped_rate_limit": stopped_at is not None,
        "stopped_at": stopped_at,
        "remaining_marked_failed": remaining_failed,
    }


def execute_scan_all_pipelines_task(
    db_opener: Callable[[], tuple[Session, Any | None]],
    db_closer: Callable[[Session, Any | None], None],
    pipeline_ids: list[str],
) -> None:
    """FastAPI BackgroundTasks entrypoint running sequential Scan All cleanly."""
    db, gen = db_opener()
    try:
        scan_all_pipelines_sync(db, pipeline_ids)
    finally:
        db_closer(db, gen)
