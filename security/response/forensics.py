"""Immutable SHA-256 hashed forensic evidence bundle collector."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from security.response.models import (
    ActionKind,
    ActionOutcome,
    ActionResult,
    ResponseAction,
    ResponseContext,
    utc_now_iso,
)
from security.response.providers import (
    GitHubActionsProvider,
    compute_idempotency_key,
    validate_repository_slug,
)
from security.response.redact import redact_mapping, redact_secrets

_COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_SAFE_BUNDLE_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_bundle_dir_name(event_id: str, idempotency_key: str) -> str:
    sanitized = _SAFE_BUNDLE_ID_RE.sub("_", event_id).strip("._-") or "event"
    return f"{sanitized[:48]}_{idempotency_key[:12]}"


def _validate_rel_repo_path(workflow_path: str) -> str:
    cleaned = workflow_path.replace("\\", "/").lstrip("/")
    parts = [p for p in cleaned.split("/") if p]
    if not parts or any(p in {".", ".."} for p in parts):
        raise ValueError("workflow_path must be a relative path without traversal segments")
    return "/".join(parts)


class ForensicCollector(ResponseAction):
    """Collect event metadata, logs, and workflow snapshots into a write-once hashed bundle."""

    kind = ActionKind.COLLECT_FORENSICS
    provider_name = "forensic-collector"

    def __init__(
        self,
        evidence_root: Path,
        *,
        github_provider: GitHubActionsProvider | None = None,
        max_bytes: int = 5 * 1024 * 1024,
    ) -> None:
        self._evidence_root = evidence_root
        self._github = github_provider
        self._max_bytes = max_bytes

    def _fetch_remote_forensics(
        self,
        context: ResponseContext,
        secrets_tuple: tuple[str, ...],
    ) -> tuple[dict[str, Any], bytes | None, str | None, list[str]]:
        """Best-effort remote evidence collection when dry_run=False and provider is configured."""
        warnings: list[str] = []
        run_metadata: dict[str, Any] = {}
        run_logs_bytes: bytes | None = None
        workflow_content: str | None = None

        if self._github is None:
            return run_metadata, run_logs_bytes, workflow_content, warnings

        try:
            owner, repo = validate_repository_slug(context.repository)
        except ValueError as exc:
            warnings.append(str(exc))
            return run_metadata, run_logs_bytes, workflow_content, warnings

        try:
            with self._github.build_client() as client:
                if context.run_id and context.run_id > 0:
                    run_resp = client.get(f"/repos/{owner}/{repo}/actions/runs/{context.run_id}")
                    if run_resp.status_code == 200:
                        run_metadata = redact_mapping(run_resp.json(), secrets_tuple)
                    else:
                        warnings.append(f"Run metadata fetch returned HTTP {run_resp.status_code}")

                    logs_resp = client.get(f"/repos/{owner}/{repo}/actions/runs/{context.run_id}/logs")
                    if logs_resp.status_code == 200:
                        raw_bytes = logs_resp.content[: self._max_bytes]
                        run_logs_bytes = raw_bytes
                    elif logs_resp.status_code in {301, 302}:
                        warnings.append("Run logs redirect skipped for token safety")
                    else:
                        warnings.append(f"Run logs fetch returned HTTP {logs_resp.status_code}")

                if context.workflow_path and context.commit_sha:
                    if not _COMMIT_SHA_RE.fullmatch(context.commit_sha):
                        warnings.append("Invalid commit_sha skipped for workflow fetch")
                    else:
                        rel_path = _validate_rel_repo_path(context.workflow_path)
                        wf_resp = client.get(
                            f"/repos/{owner}/{repo}/contents/{rel_path}",
                            params={"ref": context.commit_sha},
                        )
                        if wf_resp.status_code == 200:
                            payload = wf_resp.json()
                            encoded = payload.get("content")
                            if isinstance(encoded, str):
                                decoded = base64.b64decode(encoded.encode("ascii"), validate=False)
                                workflow_content = redact_secrets(
                                    decoded[: self._max_bytes].decode("utf-8", errors="replace"),
                                    secrets_tuple,
                                )
                        else:
                            warnings.append(f"Workflow snapshot fetch returned HTTP {wf_resp.status_code}")
        except (httpx.HTTPError, ValueError) as exc:
            warnings.append(redact_secrets(f"Remote forensic fetch error: {type(exc).__name__}", secrets_tuple))

        return run_metadata, run_logs_bytes, workflow_content, warnings

    def _read_local_workflow(self, local_path: str | None, secrets_tuple: tuple[str, ...]) -> str | None:
        if not local_path:
            return None
        path = Path(local_path)
        if path.is_symlink() or not path.is_file():
            return None
        raw = path.read_bytes()[: self._max_bytes]
        return redact_secrets(raw.decode("utf-8", errors="replace"), secrets_tuple)

    def execute(self, context: ResponseContext, *, dry_run: bool = True) -> ActionResult:
        key = compute_idempotency_key(context, self.kind)
        extra_secrets: tuple[str, ...] = (
            (self._github.settings.token,) if self._github is not None and self._github.settings.token else ()
        )

        if not self._evidence_root:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message="evidence_root must be configured",
            )

        if self._evidence_root.is_symlink():
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message="Refusing to write evidence into symlinked root",
            )

        self._evidence_root.mkdir(parents=True, exist_ok=True)
        bundle_name = _safe_bundle_dir_name(context.event_id, key)
        bundle_dir = self._evidence_root / bundle_name
        if bundle_dir.exists():
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=f"Evidence bundle already exists (write-once policy): {bundle_dir}",
            )

        run_metadata: dict[str, Any] = {}
        run_logs_bytes: bytes | None = None
        remote_workflow: str | None = None
        warnings: list[str] = []

        if not dry_run and self._github is not None:
            run_metadata, run_logs_bytes, remote_workflow, warnings = self._fetch_remote_forensics(
                context, extra_secrets
            )

        local_workflow = self._read_local_workflow(context.local_workflow_file, extra_secrets)
        workflow_snapshot = remote_workflow if remote_workflow is not None else local_workflow

        event_payload = {
            "event_id": context.event_id,
            "pipeline_id": context.pipeline_id,
            "repository": context.repository,
            "severity": context.severity,
            "run_id": context.run_id,
            "workflow_id": context.workflow_id,
            "commit_sha": context.commit_sha,
            "workflow_path": context.workflow_path,
            "collected_at_utc": utc_now_iso(),
            "dry_run": dry_run,
            "trigger_metadata": redact_mapping(context.trigger_metadata, extra_secrets),
            "remote_run_metadata": run_metadata,
            "warnings": warnings,
        }

        artifacts: dict[str, bytes] = {
            "event_metadata.json": json.dumps(event_payload, indent=2, sort_keys=True).encode("utf-8"),
        }
        if workflow_snapshot is not None:
            artifacts["workflow_at_commit.yml"] = workflow_snapshot.encode("utf-8")
        if context.local_run_logs is not None:
            artifacts["run_logs.txt"] = redact_secrets(context.local_run_logs, extra_secrets).encode("utf-8")
        elif run_logs_bytes is not None:
            # Store binary log archive as-is if zip/archive, or redact UTF-8 plain text.
            if run_logs_bytes.startswith(b"PK\x03\x04"):
                artifacts["run_logs.zip"] = run_logs_bytes
            else:
                text_log = redact_secrets(run_logs_bytes.decode("utf-8", errors="replace"), extra_secrets)
                artifacts["run_logs.txt"] = text_log.encode("utf-8")

        bundle_dir.mkdir(parents=False, exist_ok=False)
        manifest_files: dict[str, dict[str, Any]] = {}
        for filename, content in sorted(artifacts.items()):
            file_path = bundle_dir / filename
            file_path.write_bytes(content)
            os.chmod(file_path, 0o444)
            manifest_files[filename] = {
                "sha256": _sha256_bytes(content),
                "size_bytes": len(content),
            }

        manifest = {
            "schema_version": "1.0.0",
            "event_id": context.event_id,
            "repository": context.repository,
            "commit_sha": context.commit_sha,
            "idempotency_key": key,
            "created_at_utc": utc_now_iso(),
            "files": manifest_files,
        }
        manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
        manifest_path = bundle_dir / "manifest.json"
        manifest_path.write_bytes(manifest_bytes)
        os.chmod(manifest_path, 0o444)

        manifest_digest = _sha256_bytes(manifest_bytes)
        digest_file = bundle_dir / "manifest.sha256"
        digest_file.write_text(f"{manifest_digest}  manifest.json\n", encoding="utf-8")
        os.chmod(digest_file, 0o444)

        outcome = ActionOutcome.DRY_RUN if dry_run else ActionOutcome.EXECUTED
        prefix = "[DRY-RUN] " if dry_run else ""
        return ActionResult(
            action=self.kind,
            provider=self.provider_name,
            outcome=outcome,
            dry_run=dry_run,
            repository=context.repository,
            event_id=context.event_id,
            idempotency_key=key,
            evidence_path=str(bundle_dir),
            evidence_sha256=manifest_digest,
            message=f"{prefix}Wrote immutable forensic evidence bundle ({len(manifest_files)} artifact(s))",
            details={"files": sorted(manifest_files.keys()), "warnings": warnings},
        )
