"""Shared SSRF-hardened GitHub REST client helpers (used by proxy & repository scanner)."""

from __future__ import annotations

import ipaddress
import os
import re
import time
from collections import deque
from threading import Lock
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException

from app.config import Settings

OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
PIPELINE_ID_CLEAN_RE = re.compile(r"[^a-z0-9-]+")
WORKFLOW_EXT_RE = re.compile(r"\.ya?ml$", re.IGNORECASE)

_RATE_LOCK = Lock()


class GitHubClientError(Exception):
    """Structured upstream GitHub failure carrying HTTP-equivalent status and safe message."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def validate_identifier_segment(raw: str, *, kind: str) -> str:
    """Strictly validate a GitHub owner or repository name segment against SSRF/traversal."""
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
    pattern = OWNER_RE if kind == "owner" else REPO_RE
    if not pattern.fullmatch(raw):
        raise HTTPException(status_code=400, detail=f"Invalid GitHub {kind} identifier")
    return raw


def validate_upstream_base_url(settings: Settings) -> str:
    """Ensure configured GitHub REST API base URL is HTTPS and explicitly allowlisted."""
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


def normalize_repository_url(raw_url: str | None) -> str | None:
    """Canonicalize an HTTP(S) repository URL for duplicate-connection comparison."""
    if not raw_url:
        return None
    stripped = raw_url.strip()
    if not stripped:
        return None
    parsed = urlsplit(stripped)
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    path_lower = path.lower()
    port_suffix = f":{parsed.port}" if parsed.port and parsed.port not in {80, 443} else ""
    return f"{parsed.scheme.lower()}://{host}{port_suffix}{path_lower}"


def parse_github_repo_url(raw_url: str | None, settings: Settings) -> tuple[str, str] | None:
    """Extract validated (owner, repo) from an HTTPS GitHub/GHES repository URL, or None if not GitHub."""
    if not raw_url:
        return None
    stripped = raw_url.strip()
    if not stripped:
        return None
    parsed = urlsplit(stripped)
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        return None
    try:
        ipaddress.ip_address(parsed.hostname)
    except ValueError:
        pass
    else:
        return None

    host = parsed.hostname.lower()
    allowed_api_hosts = {h.strip().lower() for h in settings.github_allowed_hosts if h.strip()}
    api_host = (urlsplit(settings.github_api_base_url).hostname or "").lower()
    allowed_repo_hosts = set(allowed_api_hosts)
    if "api.github.com" in allowed_api_hosts or api_host == "api.github.com":
        allowed_repo_hosts.add("github.com")
    if api_host:
        allowed_repo_hosts.add(api_host)
    if host not in allowed_repo_hosts:
        return None

    parts = [seg for seg in parsed.path.split("/") if seg]
    if len(parts) < 2:
        return None
    raw_owner = parts[0]
    raw_repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    try:
        clean_owner = validate_identifier_segment(raw_owner, kind="owner")
        clean_repo = validate_identifier_segment(raw_repo, kind="repo")
    except HTTPException:
        return None
    return clean_owner, clean_repo


def enforce_rate_limit(
    buckets: dict[str, deque[float]],
    actor: str,
    limit_per_min: int,
    *,
    detail: str,
) -> None:
    """Sliding 60-second window rate limiter with bounded bucket cardinality."""
    now = time.monotonic()
    cutoff = now - 60.0
    with _RATE_LOCK:
        if len(buckets) >= 10_000 and actor not in buckets:
            stale_keys = [
                k for k, q in buckets.items() if not q or q[-1] <= cutoff
            ]
            for k in stale_keys:
                del buckets[k]
            if len(buckets) >= 10_000:
                raise HTTPException(
                    status_code=429,
                    detail=detail,
                    headers={"Retry-After": "60"},
                )
        bucket = buckets.setdefault(actor, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit_per_min:
            raise HTTPException(
                status_code=429,
                detail=detail,
                headers={"Retry-After": "60"},
            )
        bucket.append(now)


def suggest_pipeline_id(repo_name: str) -> str:
    """Suggest a valid lowercase pipeline identifier from a repository name."""
    cleaned = PIPELINE_ID_CLEAN_RE.sub("-", repo_name.lower()).strip("-")[:40]
    candidate = cleaned if cleaned.startswith("pipe-") else f"pipe-{cleaned or 'repo'}"
    return candidate[:48]


def get_github_token(settings: Settings) -> str:
    """Read optional server-side GitHub API token from the configured environment variable."""
    if not settings.github_proxy_token_env:
        return ""
    return os.getenv(settings.github_proxy_token_env, "").strip()


def make_github_client(
    settings: Settings,
    *,
    base_url: str,
    transport_override: httpx.BaseTransport | None = None,
    user_agent: str = "PipelineGuard-Proxy/1.0",
) -> httpx.Client:
    """Construct an SSRF-safe httpx.Client with redirects disabled and TLS verified."""
    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": user_agent,
    }
    token = get_github_token(settings)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(
        base_url=base_url,
        headers=headers,
        timeout=settings.github_proxy_timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        verify=True,
        transport=transport_override,
    )


def bounded_json_get(
    client: httpx.Client,
    url: str,
    *,
    max_bytes: int,
    has_token: bool = False,
) -> tuple[int, Any, httpx.Headers]:
    """Execute bounded GET rejecting redirects and oversized responses."""
    resp = client.get(url)
    if 300 <= resp.status_code < 400:
        raise GitHubClientError(502, "Upstream redirect refused")
    if len(resp.content) > max_bytes:
        raise GitHubClientError(502, "Upstream response exceeded max size")
    if resp.status_code == 429 or (
        resp.status_code in {401, 403}
        and (resp.headers.get("x-ratelimit-remaining", "") or "").strip() == "0"
    ):
        raise GitHubClientError(
            429,
            format_github_access_error(resp.status_code, headers=resp.headers, has_token=has_token),
        )
    if resp.status_code in {401, 403, 404}:
        return resp.status_code, None, resp.headers
    if resp.status_code >= 400:
        raise GitHubClientError(502, f"Upstream GitHub API error (status {resp.status_code})")
    try:
        return resp.status_code, resp.json(), resp.headers
    except ValueError as exc:
        raise GitHubClientError(502, "Invalid JSON from upstream GitHub API") from exc


def verify_public_github_repository(
    owner: str,
    repo: str,
    settings: Settings,
    *,
    transport_override: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Verify via GitHub API that the target repository exists and is strictly public."""
    clean_owner = validate_identifier_segment(owner, kind="owner")
    clean_repo = validate_identifier_segment(repo, kind="repo")
    base_url = validate_upstream_base_url(settings)
    safe_owner, safe_repo = encode_repo_segments(clean_owner, clean_repo)
    has_token = bool(get_github_token(settings))

    try:
        with make_github_client(
            settings,
            base_url=base_url,
            transport_override=transport_override,
        ) as client:
            status_code, repo_json, headers = bounded_json_get(
                client,
                f"/repos/{safe_owner}/{safe_repo}",
                max_bytes=settings.github_proxy_max_bytes,
                has_token=has_token,
            )
    except GitHubClientError:
        raise
    except httpx.TimeoutException as exc:
        raise GitHubClientError(504, "Upstream GitHub API timed out") from exc
    except httpx.HTTPError as exc:
        raise GitHubClientError(502, "Upstream GitHub API request failed") from exc

    if status_code in {401, 403}:
        raise GitHubClientError(
            status_code,
            format_github_access_error(
                status_code,
                headers=headers,
                has_token=has_token,
                context=f"repository '{clean_owner}/{clean_repo}'",
            ),
        )
    if status_code == 404 or not isinstance(repo_json, dict):
        raise GitHubClientError(404, "GitHub repository not found or is private")
    if repo_json.get("private") is not False:
        raise GitHubClientError(403, "Only public GitHub repositories are supported")
    return repo_json


def is_rate_limit_error(status_code: int | None = None, error_text: str | None = None) -> bool:
    """Return True when a GitHub response or scan error reflects an upstream API rate limit."""
    if status_code == 429:
        return True
    lower = (error_text or "").lower()
    return "http 429" in lower or "rate limit" in lower


def format_github_access_error(
    status_code: int,
    *,
    headers: httpx.Headers | None,
    has_token: bool,
    context: str = "repository",
) -> str:
    """Produce a clear, non-secret-bearing error message for GitHub API failures."""
    remaining = (headers.get("x-ratelimit-remaining", "") if headers else "").strip()
    if status_code == 429 or (status_code in {401, 403} and remaining == "0"):
        if not has_token:
            return (
                "GitHub API rate limit exceeded (HTTP 429; unauthenticated requests are capped at 60/hour). "
                "Configure a fine-grained read-only GITHUB_TOKEN on the server or retry later."
            )
        return "GitHub API rate limit exceeded (HTTP 429); retry shortly."
    if status_code in {401, 403}:
        return (
            f"GitHub {context} access was denied (HTTP {status_code}). "
            "Configure a valid GITHUB_TOKEN on the server if this repository is private."
        )
    if status_code == 404:
        if not has_token:
            return (
                f"GitHub {context} not found (HTTP 404). "
                "If this is a private repository, configure GITHUB_TOKEN on the server."
            )
        return f"GitHub {context} was not found (HTTP 404)."
    return f"GitHub request failed with HTTP {status_code}."


def encode_repo_segments(owner: str, repo: str) -> tuple[str, str]:
    """URL-encode already-validated owner and repository segments."""
    return quote(owner, safe=""), quote(repo, safe="")
