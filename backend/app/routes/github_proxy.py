"""Hardened public GitHub repository metadata proxy with IP rate limiting."""

from __future__ import annotations

from collections import deque
from typing import Annotated, Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.auth import PublicRequest, get_client_ip
from app.config import get_settings
from app.services.github_client import (
    WORKFLOW_EXT_RE,
    GitHubClientError,
    bounded_json_get,
    encode_repo_segments,
    enforce_rate_limit,
    make_github_client,
    suggest_pipeline_id,
    validate_identifier_segment,
    validate_upstream_base_url,
)

router = APIRouter(prefix="/api/integrations/github", tags=["GitHub Integration"])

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
    _RATE_BUCKETS.clear()


@router.get("/repository", response_model=GitHubRepoMetadataResponse)
def resolve_github_repository(
    request: Request,
    _user: PublicRequest,
    owner: str = Query(min_length=1, max_length=39),
    repo: str = Query(min_length=1, max_length=100),
) -> GitHubRepoMetadataResponse:
    """Resolve safe public GitHub repository metadata via server-side allowlisted API host."""
    settings = get_settings()
    if not settings.github_proxy_enabled:
        raise HTTPException(status_code=404, detail="GitHub proxy endpoint is disabled")

    clean_owner = validate_identifier_segment(owner, kind="owner")
    clean_repo = validate_identifier_segment(repo, kind="repo")
    base_url = validate_upstream_base_url(settings)

    client_ip = get_client_ip(request)
    enforce_rate_limit(
        _RATE_BUCKETS,
        f"ip:{client_ip}",
        settings.github_proxy_rate_limit_per_min,
        detail="GitHub proxy rate limit exceeded",
    )

    safe_owner, safe_repo = encode_repo_segments(clean_owner, clean_repo)

    try:
        with make_github_client(
            settings,
            base_url=base_url,
            transport_override=_TRANSPORT_OVERRIDE,
        ) as client:
            status_code, repo_json, _ = bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}",
                max_bytes=settings.github_proxy_max_bytes,
            )
            if status_code in {401, 403}:
                raise HTTPException(status_code=status_code, detail="GitHub repository access forbidden or rate-limited")
            if status_code == 404 or not isinstance(repo_json, dict):
                raise HTTPException(status_code=404, detail="GitHub repository not found")
            if repo_json.get("private") is not False:
                raise HTTPException(status_code=403, detail="Only public GitHub repositories are supported")

            raw_default_branch = repo_json.get("default_branch")
            default_branch = str(raw_default_branch).strip() if raw_default_branch else "main"

            wf_status, wf_json, _ = bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}/contents/.github/workflows?ref={quote(default_branch, safe='')}",
                max_bytes=settings.github_proxy_max_bytes,
            )
            workflows: list[str] = []
            if wf_status == 200 and isinstance(wf_json, list):
                for item in wf_json:
                    if isinstance(item, dict) and item.get("type") == "file":
                        name = str(item.get("name") or "")
                        if WORKFLOW_EXT_RE.search(name):
                            workflows.append(name)

            br_status, br_json, _ = bounded_json_get(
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
    except GitHubClientError as exc:
        if exc.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail=exc.message,
                headers={"Retry-After": "60"},
            ) from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Upstream GitHub API timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Upstream GitHub API request failed") from exc

    return GitHubRepoMetadataResponse(
        owner=clean_owner,
        repo=clean_repo,
        suggestedId=suggest_pipeline_id(clean_repo),
        defaultBranch=default_branch,
        branches=branches,
        workflows=workflows,
        source="github-proxy",
        notFoundOrEmpty=len(workflows) == 0,
    )
