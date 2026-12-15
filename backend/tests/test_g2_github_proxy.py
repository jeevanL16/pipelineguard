"""Tests for G2 hardened GitHub repository proxy endpoint (SSRF, errors, rate-limit, flag-off)."""

from __future__ import annotations

import secrets

import httpx
import pytest
from app.auth import hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.routes.github_proxy import reset_proxy_rate_limit_for_tests, set_proxy_transport_for_tests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ORIGIN = "https://console.example.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}


@pytest.fixture(autouse=True)
def _reset_proxy_state(monkeypatch: pytest.MonkeyPatch):
    get_settings.cache_clear()
    reset_proxy_rate_limit_for_tests()
    set_proxy_transport_for_tests(None)
    yield
    set_proxy_transport_for_tests(None)
    reset_proxy_rate_limit_for_tests()
    monkeypatch.undo()
    get_settings.cache_clear()


def _make_proxy_client(monkeypatch: pytest.MonkeyPatch, extra: dict[str, str] | None = None):
    password = secrets.token_urlsafe(24)
    env = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
        "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
        "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
        "PIPELINEGUARD_GITHUB_PROXY_ENABLED": "true",
    }
    if extra:
        env.update(extra)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def test_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000))
    return client, engine, password


def _login(client: TestClient, password: str) -> None:
    assert (
        client.post(
            "/api/auth/login",
            headers=CSRF,
            json={"username": "operator", "password": password, "browser_session": True},
        ).status_code
        == 200
    )


def test_github_proxy_disabled_by_default_and_requires_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, password = _make_proxy_client(
        monkeypatch, {"PIPELINEGUARD_GITHUB_PROXY_ENABLED": "false"}
    )
    try:
        assert client.get("/api/integrations/github/repository?owner=acme&repo=app").status_code == 401
        _login(client, password)
        assert client.get("/api/integrations/github/repository?owner=acme&repo=app").status_code == 404
    finally:
        client.close()
        engine.dispose()


def test_github_proxy_blocks_ssrf_and_invalid_identifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, password = _make_proxy_client(monkeypatch)
    try:
        _login(client, password)
        bad_pairs = [
            ("user@evil.com", "repo"),
            ("acme", "repo@evil.com"),
            ("//evil.com", "repo"),
            ("acme", "repo/extra"),
            ("%2e%2e", "repo"),
            ("..", "repo"),
            ("acme", ".."),
            ("127.0.0.1", "repo"),
            ("acme", "169.254.169.254"),
            ("::1", "repo"),
            ("acme", "repo?admin=1"),
        ]
        for bad_owner, bad_repo in bad_pairs:
            res = client.get(
                "/api/integrations/github/repository",
                params={"owner": bad_owner, "repo": bad_repo},
            )
            assert res.status_code in {400, 422}, f"Accepted unsafe owner/repo: {(bad_owner, bad_repo)}"
    finally:
        client.close()
        engine.dispose()


def test_github_proxy_allowlist_redirects_and_upstream_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    # Non-allowlisted base host rejected cleanly
    c_bad_host, e_bad, pw_bad = _make_proxy_client(
        monkeypatch,
        {
            "PIPELINEGUARD_GITHUB_API_BASE_URL": "https://ghes.evil.example/api/v3",
            "PIPELINEGUARD_GITHUB_ALLOWED_HOSTS": "api.github.com",
        },
    )
    try:
        _login(c_bad_host, pw_bad)
        assert c_bad_host.get("/api/integrations/github/repository?owner=acme&repo=app").status_code == 500
    finally:
        c_bad_host.close()
        e_bad.dispose()

    # Valid GHES host + mocked upstream responses (403, 404, 429, 502 redirect, 500, timeout, oversized, 200)
    monkeypatch.setenv("GITHUB_PROXY_TEST_TOK", "ghp_server_side_secret")
    client, engine, password = _make_proxy_client(
        monkeypatch,
        {
            "PIPELINEGUARD_GITHUB_API_BASE_URL": "https://ghes.company.test/api/v3",
            "PIPELINEGUARD_GITHUB_ALLOWED_HOSTS": "ghes.company.test",
            "PIPELINEGUARD_GITHUB_PROXY_TOKEN_ENV": "GITHUB_PROXY_TEST_TOK",
            "PIPELINEGUARD_GITHUB_PROXY_MAX_BYTES": "2048",
            "PIPELINEGUARD_GITHUB_PROXY_RATE_LIMIT": "10",
        },
    )
    try:
        _login(client, password)
        mode = {"val": "ok"}
        seen_auth: list[str] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            seen_auth.append(request.headers.get("authorization", ""))
            m = mode["val"]
            if m == "redirect":
                return httpx.Response(302, headers={"Location": "https://other-host.evil/steal"})
            if m == "403":
                return httpx.Response(403, json={"message": "Forbidden"})
            if m == "404":
                return httpx.Response(404, json={"message": "Not Found"})
            if m == "429":
                return httpx.Response(429, json={"message": "Rate limit"})
            if m == "500":
                return httpx.Response(500, text="server crash")
            if m == "timeout":
                raise httpx.ReadTimeout("timed out", request=request)
            if m == "oversized":
                return httpx.Response(200, content=b"{" + b"a" * 3000 + b"}")
            if str(request.url).endswith("/contents/.github/workflows?ref=main"):
                return httpx.Response(200, json=[{"type": "file", "name": "ci.yml"}])
            if "/branches" in str(request.url):
                return httpx.Response(200, json=[{"name": "main"}, {"name": "release"}])
            return httpx.Response(200, json={"default_branch": "main", "private_secret": "omit"})

        set_proxy_transport_for_tests(httpx.MockTransport(_handler))

        ok = client.get("/api/integrations/github/repository?owner=acme&repo=app")
        assert ok.status_code == 200
        assert ok.json() == {
            "owner": "acme",
            "repo": "app",
            "suggestedId": "pipe-app",
            "defaultBranch": "main",
            "branches": ["main", "release"],
            "workflows": ["ci.yml"],
            "source": "github-proxy",
            "notFoundOrEmpty": False,
        }
        assert seen_auth[0] == "Bearer ghp_server_side_secret"

        for key, expected_code in (
            ("redirect", 502),
            ("403", 403),
            ("404", 404),
            ("429", 429),
            ("500", 502),
            ("timeout", 504),
            ("oversized", 502),
        ):
            mode["val"] = key
            resp = client.get("/api/integrations/github/repository?owner=acme&repo=app")
            assert resp.status_code == expected_code

        # Remaining rate-limit budget exhausted -> 429
        mode["val"] = "ok"
        codes = [
            client.get("/api/integrations/github/repository?owner=acme&repo=app").status_code
            for _ in range(5)
        ]
        assert 429 in codes
    finally:
        client.close()
        engine.dispose()
