"""Hardened GitHub repository metadata proxy behind DashboardUser authentication."""

from __future__ import annotations

import ipaddress
import os
import re
import time
from collections import deque
from threading import Lock
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from app.auth import require_dashboard_user
from app.config import Settings, get_settings

router = APIRouter(prefix="/api/integrations/github", tags=["GitHub Integration"])

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_PIPELINE_ID_CLEAN_RE = re.compile(r"[^a-z0-9-]+")
_WORKFLOW_EXT_RE = re.compile(r"\.ya?ml$", re.IGNORECASE)

_RATE_LOCK = Lock()
_RATE_BUCKETS: dict[str, deque[float]] = {}
_TRANSPORT_OVERRIDE: httpx.BaseTransport | None = None


class GitHubRepoMetadataResponse(BaseModel):
    """Minimal repository metadata fields required by ConnectRepositoryForm."""

    owner: str
    repo: str
    suggestedId: str
    defaultBranch: str
    branches: list[str]
    workflows: list[str]
    source: str
    notFoundOrEmpty: bool = False


def set_proxy_transport_for_tests(transport: httpx.BaseTransport | None) -> None:
    """Test helper allowing httpx.MockTransport injection without global patching."""
    global _TRANSPORT_OVERRIDE
    _TRANSPORT_OVERRIDE = transport


def reset_proxy_rate_limit_for_tests() -> None:
    """Clear per-actor proxy rate-limit buckets for test isolation."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def _validate_identifier_segment(raw: str, *, kind: str) -> str:
    if not raw or any(ch in raw for ch in ("%", "/", "\\", "@", ":", "?", "#", " ", "\t", "\r", "\n")):
        raise HTTPException(status_code=400, detail=f"Invalid GitHub {kind} identifier")
    if ".." in raw or raw in {".", ".."}:
        raise HTTPException(status_code=400, detail=f"Invalid GitHub {kind} identifier")
    try:
        ipaddress.ip_address(raw)
    except ValueError:
        pass
    else:
        raise HTTPException(status_code=400, detail=f"IP literals are forbidden in GitHub {kind}")
    pattern = _OWNER_RE if kind == "owner" else _REPO_RE
    if not pattern.fullmatch(raw):
        raise HTTPException(status_code=400, detail=f"Invalid GitHub {kind} identifier")
    return raw


def _validate_upstream_base_url(settings: Settings) -> str:
    raw = settings.github_api_base_url.strip().rstrip("/")
    parsed = urlsplit(raw)
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=500, detail="Configured GitHub API base URL is invalid")
    try:
        ipaddress.ip_address(parsed.hostname)
    except ValueError:
        pass
    else:
        raise HTTPException(status_code=500, detail="Configured GitHub API host cannot be an IP literal")
    allowed = {h.strip().lower() for h in settings.github_allowed_hosts if h.strip()}
    if parsed.hostname.lower() not in allowed:
        raise HTTPException(status_code=500, detail="Configured GitHub API host is not allowlisted")
    return raw


def _enforce_rate_limit(actor: str, limit_per_min: int) -> None:
    now = time.monotonic()
    cutoff = now - 60.0
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS.setdefault(actor, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit_per_min:
            raise HTTPException(
                status_code=429,
                detail="GitHub proxy rate limit exceeded",
                headers={"Retry-After": "60"},
            )
        bucket.append(now)


def _suggest_pipeline_id(repo_name: str) -> str:
    cleaned = _PIPELINE_ID_CLEAN_RE.sub("-", repo_name.lower()).strip("-")[:40]
    candidate = cleaned if cleaned.startswith("pipe-") else f"pipe-{cleaned or 'repo'}"
    return candidate[:48]


def _bounded_json_get(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
) -> tuple[int, Any]:
    resp = client.get(url)
    if 300 <= resp.status_code < 400:
        raise HTTPException(status_code=502, detail="Upstream redirect refused")
    if len(resp.content) > max_bytes:
        raise HTTPException(status_code=502, detail="Upstream response exceeded max size")
    if resp.status_code in {403, 404}:
        return resp.status_code, None
    if resp.status_code == 429:
        raise HTTPException(
            status_code=429,
            detail="Upstream GitHub rate limit exceeded",
            headers={"Retry-After": "60"},
        )
    if resp.status_code >= 500 or resp.status_code >= 400:
        raise HTTPException(status_code=502, detail="Upstream GitHub API error")
    try:
        return resp.status_code, resp.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Invalid JSON from upstream GitHub API") from exc


@router.get("/repository", response_model=GitHubRepoMetadataResponse)
def resolve_github_repository(
    request: Request,
    user: Annotated[dict[str, Any], Depends(require_dashboard_user)],
    owner: str = Query(min_length=1, max_length=39),
    repo: str = Query(min_length=1, max_length=100),
) -> GitHubRepoMetadataResponse:
    """Resolve safe GitHub repository metadata via server-side allowlisted API host."""
    settings = get_settings()
    if not settings.github_proxy_enabled:
        raise HTTPException(status_code=404, detail="GitHub proxy endpoint is disabled")

    clean_owner = _validate_identifier_segment(owner, kind="owner")
    clean_repo = _validate_identifier_segment(repo, kind="repo")
    base_url = _validate_upstream_base_url(settings)

    client_ip = request.client.host if request.client else "unknown"
    _enforce_rate_limit(f"{user.get('username', 'op')}:{client_ip}", settings.github_proxy_rate_limit_per_min)

    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PipelineGuard-Proxy/1.0",
    }
    token = os.getenv(settings.github_proxy_token_env, "").strip() if settings.github_proxy_token_env else ""
    if token:
        headers["Authorization"] = f"Bearer {token}"

    safe_owner = quote(clean_owner, safe="")
    safe_repo = quote(clean_repo, safe="")

    try:
        with httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=settings.github_proxy_timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            verify=True,
            transport=_TRANSPORT_OVERRIDE,
        ) as client:
            status_code, repo_json = _bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}",
                max_bytes=settings.github_proxy_max_bytes,
            )
            if status_code == 403:
                raise HTTPException(status_code=403, detail="GitHub repository access forbidden or rate-limited")
            if status_code == 404 or not isinstance(repo_json, dict):
                raise HTTPException(status_code=404, detail="GitHub repository not found")

            raw_default_branch = repo_json.get("default_branch")
            default_branch = str(raw_default_branch).strip() if raw_default_branch else "main"

            wf_status, wf_json = _bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}/contents/.github/workflows?ref={quote(default_branch, safe='')}",
                max_bytes=settings.github_proxy_max_bytes,
            )
            workflows: list[str] = []
            if wf_status == 200 and isinstance(wf_json, list):
                for item in wf_json:
                    if isinstance(item, dict) and item.get("type") == "file":
                        name = str(item.get("name") or "")
                        if _WORKFLOW_EXT_RE.search(name):
                            workflows.append(name)

            br_status, br_json = _bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}/branches?per_page=10",
                max_bytes=settings.github_proxy_max_bytes,
            )
            branches = [default_branch]
            if br_status == 200 and isinstance(br_json, list):
                for item in br_json:
                    if isinstance(item, dict) and item.get("name"):
                        bname = str(item["name"])
                        if bname not in branches:
                            branches.append(bname)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Upstream GitHub API timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Upstream GitHub API request failed") from exc

    return GitHubRepoMetadataResponse(
        owner=clean_owner,
        repo=clean_repo,
        suggestedId=_suggest_pipeline_id(clean_repo),
        defaultBranch=default_branch,
        branches=branches,
        workflows=workflows,
        source="github-proxy",
        notFoundOrEmpty=len(workflows) == 0,
    )
