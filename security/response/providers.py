"""GitHub Actions and rollback providers for PipelineGuard incident response."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from security.response.models import (
    ActionKind,
    ActionOutcome,
    ActionResult,
    ResponseAction,
    ResponseContext,
)
from security.response.redact import redact_secrets

_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/+~-]{0,127}$")
_ENV_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def compute_idempotency_key(context: ResponseContext, action: ActionKind) -> str:
    """Compute a stable SHA-256 idempotency key for an event and response action."""
    raw = "|".join(
        [
            context.event_id,
            action.value,
            context.repository,
            str(context.run_id or ""),
            str(context.workflow_id or ""),
            str(context.previous_release_tag or ""),
            str(context.commit_sha or ""),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_api_base_url(base_url: str, *, allow_insecure_http: bool = False) -> str:
    """Validate an HTTPS API base URL (including GHES /api/v3 prefixes) without hardcoded URLs."""
    cleaned = base_url.strip().rstrip("/")
    if not cleaned or any(ch.isspace() for ch in cleaned) or "\\" in cleaned:
        raise ValueError("API base URL must be a non-empty URL without whitespace or backslashes")
    parsed = urlsplit(cleaned)
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("API base URL must not contain credentials, query parameters, or fragments")
    if not parsed.hostname:
        raise ValueError("API base URL must include a valid hostname")
    if parsed.scheme == "https":
        return cleaned
    if allow_insecure_http and parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        return cleaned
    raise ValueError("API base URL must use https (or localhost http only when explicitly permitted)")


def validate_repository_slug(repository: str) -> tuple[str, str]:
    """Validate owner/repo format and return (owner, repo) without path traversal."""
    if not _REPO_RE.fullmatch(repository):
        raise ValueError("Repository must follow owner/repo syntax")
    owner, repo = repository.split("/", 1)
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("Repository slug cannot contain dot path segments")
    return owner, repo


def validate_workflow_identifier(workflow_id: str | None) -> str:
    """Validate a workflow ID or workflow filename."""
    if not workflow_id or not _SAFE_SEGMENT_RE.fullmatch(workflow_id) or workflow_id in {".", ".."}:
        raise ValueError("workflow_id must be a non-empty numeric ID or workflow filename")
    return workflow_id


@dataclass(frozen=True)
class GitHubApiSettings:
    """Connection settings for GitHub / GitHub Enterprise Server REST calls."""

    api_base_url: str
    token: str = ""
    timeout_seconds: float = 10.0
    api_version: str = "2022-11-28"
    allow_insecure_http: bool = False
    transport: httpx.BaseTransport | None = None


class GitHubActionsProvider:
    """Factory and shared REST client logic for GitHub Actions & GHES remediation."""

    provider_name = "github-actions"

    def __init__(self, settings: GitHubApiSettings) -> None:
        self.settings = settings

    def build_client(self) -> httpx.Client:
        """Create a hardened httpx.Client without redirects or ambient env proxies."""
        base_url = validate_api_base_url(
            self.settings.api_base_url,
            allow_insecure_http=self.settings.allow_insecure_http,
        )
        if not self.settings.token.strip():
            raise ValueError("GitHub token is required for live API execution")
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.settings.token}",
            "X-GitHub-Api-Version": self.settings.api_version,
            "User-Agent": "PipelineGuard-Response/1.0",
        }
        return httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=self.settings.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            transport=self.settings.transport,
        )

    def cancel_run_action(self) -> CancelWorkflowRunAction:
        return CancelWorkflowRunAction(self)

    def disable_workflow_action(self) -> DisableWorkflowAction:
        return DisableWorkflowAction(self)

    def rollback_action(self, *, mode: str = "deployments") -> RollbackAction:
        return RollbackAction(self, mode=mode)


def _classify_http_failure(status_code: int, body_text: str, *, extra_secrets: tuple[str, ...]) -> str:
    sanitized_body = redact_secrets(body_text[:200], extra_secrets)
    if status_code == 401:
        return "GitHub API authentication failed (HTTP 401)"
    if status_code == 403:
        return f"GitHub API forbidden or insufficient token scope (HTTP 403): {sanitized_body}".rstrip(": ")
    if status_code == 404:
        return "Target GitHub resource not found (HTTP 404)"
    if status_code == 429:
        return "GitHub API rate limit exceeded (HTTP 429)"
    if 500 <= status_code <= 599:
        return f"GitHub API server error (HTTP {status_code})"
    return f"GitHub API rejected request (HTTP {status_code}): {sanitized_body}".rstrip(": ")


def _post_or_put(
    provider: GitHubActionsProvider,
    method: str,
    path: str,
    *,
    json_body: dict[str, object] | None,
    success_statuses: set[int],
    action: ActionKind,
    context: ResponseContext,
    key: str,
    success_message: str,
) -> ActionResult:
    secrets = (provider.settings.token,)
    try:
        with provider.build_client() as client:
            response = client.request(method, path, json=json_body)
    except httpx.TimeoutException:
        return ActionResult(
            action=action,
            provider=provider.provider_name,
            outcome=ActionOutcome.FAILED,
            dry_run=False,
            repository=context.repository,
            event_id=context.event_id,
            idempotency_key=key,
            message=f"GitHub API request timed out after {provider.settings.timeout_seconds}s",
        )
    except httpx.HTTPError as exc:
        return ActionResult(
            action=action,
            provider=provider.provider_name,
            outcome=ActionOutcome.FAILED,
            dry_run=False,
            repository=context.repository,
            event_id=context.event_id,
            idempotency_key=key,
            message=redact_secrets(f"GitHub API transport error: {type(exc).__name__}", secrets),
        )
    except ValueError as exc:
        return ActionResult(
            action=action,
            provider=provider.provider_name,
            outcome=ActionOutcome.FAILED,
            dry_run=False,
            repository=context.repository,
            event_id=context.event_id,
            idempotency_key=key,
            message=redact_secrets(str(exc), secrets),
        )

    if response.status_code in success_statuses:
        return ActionResult(
            action=action,
            provider=provider.provider_name,
            outcome=ActionOutcome.EXECUTED,
            dry_run=False,
            repository=context.repository,
            event_id=context.event_id,
            idempotency_key=key,
            http_status=response.status_code,
            message=success_message,
        )

    retry_after = response.headers.get("Retry-After")
    details: dict[str, object] = {}
    if retry_after and retry_after.isdigit():
        details["retry_after_seconds"] = int(retry_after)
    return ActionResult(
        action=action,
        provider=provider.provider_name,
        outcome=ActionOutcome.FAILED,
        dry_run=False,
        repository=context.repository,
        event_id=context.event_id,
        idempotency_key=key,
        http_status=response.status_code,
        message=_classify_http_failure(response.status_code, response.text, extra_secrets=secrets),
        details=details,
    )


class CancelWorkflowRunAction(ResponseAction):
    """Cancel an active GitHub Actions workflow run."""

    kind = ActionKind.CANCEL_RUN
    provider_name = "github-actions"

    def __init__(self, provider: GitHubActionsProvider) -> None:
        self._provider = provider

    def execute(self, context: ResponseContext, *, dry_run: bool = True) -> ActionResult:
        key = compute_idempotency_key(context, self.kind)
        try:
            owner, repo = validate_repository_slug(context.repository)
        except ValueError as exc:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=str(exc),
            )
        if context.run_id is None or context.run_id <= 0:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message="A positive integer run_id is required to cancel a workflow run",
            )
        endpoint = f"/repos/{owner}/{repo}/actions/runs/{context.run_id}/cancel"
        if dry_run:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.DRY_RUN,
                dry_run=True,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=f"[DRY-RUN] Would POST {endpoint} to cancel run {context.run_id}",
                details={"method": "POST", "endpoint": endpoint},
            )
        return _post_or_put(
            self._provider,
            "POST",
            endpoint,
            json_body=None,
            success_statuses={202},
            action=self.kind,
            context=context,
            key=key,
            success_message=f"Cancelled workflow run {context.run_id} on {owner}/{repo}",
        )


class DisableWorkflowAction(ResponseAction):
    """Disable a vulnerable GitHub Actions workflow via REST API."""

    kind = ActionKind.DISABLE_WORKFLOW
    provider_name = "github-actions"

    def __init__(self, provider: GitHubActionsProvider) -> None:
        self._provider = provider

    def execute(self, context: ResponseContext, *, dry_run: bool = True) -> ActionResult:
        key = compute_idempotency_key(context, self.kind)
        try:
            owner, repo = validate_repository_slug(context.repository)
            wf_id = validate_workflow_identifier(context.workflow_id)
        except ValueError as exc:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=str(exc),
            )
        endpoint = f"/repos/{owner}/{repo}/actions/workflows/{wf_id}/disable"
        if dry_run:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.DRY_RUN,
                dry_run=True,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=f"[DRY-RUN] Would PUT {endpoint} to disable workflow {wf_id}",
                details={"method": "PUT", "endpoint": endpoint},
            )
        return _post_or_put(
            self._provider,
            "PUT",
            endpoint,
            json_body=None,
            success_statuses={204},
            action=self.kind,
            context=context,
            key=key,
            success_message=f"Disabled workflow {wf_id} on {owner}/{repo}",
        )


class RollbackAction(ResponseAction):
    """Trigger a rollback deployment to a prior trusted release tag via GitHub REST API."""

    kind = ActionKind.ROLLBACK_RELEASE
    provider_name = "github-actions"

    def __init__(self, provider: GitHubActionsProvider, *, mode: str = "deployments") -> None:
        if mode not in {"deployments", "workflow_dispatch"}:
            raise ValueError("RollbackAction mode must be 'deployments' or 'workflow_dispatch'")
        self._provider = provider
        self._mode = mode

    def execute(self, context: ResponseContext, *, dry_run: bool = True) -> ActionResult:
        key = compute_idempotency_key(context, self.kind)
        try:
            owner, repo = validate_repository_slug(context.repository)
        except ValueError as exc:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=str(exc),
            )
        tag = (context.previous_release_tag or "").strip()
        if not tag or ".." in tag or not _TAG_RE.fullmatch(tag):
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message="A valid previous_release_tag is required for rollback",
            )
        environment = (context.target_environment or "").strip()
        if not _ENV_NAME_RE.fullmatch(environment):
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.FAILED,
                dry_run=dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message="A valid target_environment is required for rollback",
            )

        if self._mode == "deployments":
            endpoint = f"/repos/{owner}/{repo}/deployments"
            payload: dict[str, object] = {
                "ref": tag,
                "environment": environment,
                "auto_merge": False,
                "required_contexts": [],
                "description": f"PipelineGuard rollback triggered by {context.event_id}",
            }
            expected_codes = {201, 202}
        else:
            try:
                wf_id = validate_workflow_identifier(context.workflow_id)
            except ValueError as exc:
                return ActionResult(
                    action=self.kind,
                    provider=self.provider_name,
                    outcome=ActionOutcome.FAILED,
                    dry_run=dry_run,
                    repository=context.repository,
                    event_id=context.event_id,
                    idempotency_key=key,
                    message=str(exc),
                )
            endpoint = f"/repos/{owner}/{repo}/actions/workflows/{wf_id}/dispatches"
            payload = {
                "ref": tag,
                "inputs": {"environment": environment, "reason_event_id": context.event_id},
            }
            expected_codes = {204}

        if dry_run:
            return ActionResult(
                action=self.kind,
                provider=self.provider_name,
                outcome=ActionOutcome.DRY_RUN,
                dry_run=True,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=(
                    f"[DRY-RUN] Would POST {endpoint} to roll back {environment} "
                    f"to release tag {tag}"
                ),
                details={"method": "POST", "endpoint": endpoint, "tag": tag, "environment": environment},
            )

        return _post_or_put(
            self._provider,
            "POST",
            endpoint,
            json_body=payload,
            success_statuses=expected_codes,
            action=self.kind,
            context=context,
            key=key,
            success_message=f"Triggered rollback to {tag} ({environment}) on {owner}/{repo}",
        )
