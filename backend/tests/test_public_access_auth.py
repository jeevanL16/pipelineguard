"""Tests for public-access scanning separation, public-repo-only enforcement, and abuse limits."""

from __future__ import annotations

import base64
import secrets

import httpx
import pytest
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.models.pipeline import Pipeline
from app.routes.github_proxy import reset_proxy_rate_limit_for_tests, set_proxy_transport_for_tests
from app.services import repo_scanner
from app.services.repo_scanner import reset_scan_rate_limit_for_tests, set_scan_transport_for_tests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ORIGIN = "https://public.pipelineguard.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}


def _b64(text: str) -> dict[str, object]:
    raw = text.encode("utf-8")
    return {
        "type": "file",
        "size": len(raw),
        "encoding": "base64",
        "content": base64.b64encode(raw).decode("ascii"),
    }


@pytest.fixture(autouse=True)
def _reset_limits(monkeypatch: pytest.MonkeyPatch):
    get_settings.cache_clear()
    reset_proxy_rate_limit_for_tests()
    reset_scan_rate_limit_for_tests()
    set_proxy_transport_for_tests(None)
    set_scan_transport_for_tests(None)
    yield
    set_proxy_transport_for_tests(None)
    set_scan_transport_for_tests(None)
    reset_proxy_rate_limit_for_tests()
    reset_scan_rate_limit_for_tests()
    monkeypatch.undo()
    get_settings.cache_clear()


def _make_client(monkeypatch: pytest.MonkeyPatch, extra: dict[str, str] | None = None):
    operator_token = secrets.token_urlsafe(32)
    scanner_token = secrets.token_urlsafe(32)
    env = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "public.pipelineguard.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": operator_token,
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
        "PIPELINEGUARD_GITHUB_PROXY_ENABLED": "true",
        "GITHUB_TOKEN": "ghp_server_only_token_do_not_leak",
    }
    if extra:
        env.update(extra)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app()

    def test_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    client = TestClient(app, base_url=ORIGIN, client=("198.51.100.42", 41234))
    return client, engine, operator_token, scanner_token


def _public_github_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/repos/octocat/hello-world":
        return httpx.Response(200, json={"default_branch": "main", "private": False})
    if path == "/repos/octocat/hello-world/branches/main":
        return httpx.Response(200, json={"commit": {"sha": "1111222233334444555566667777888899990000"}})
    if path == "/repos/octocat/hello-world/branches":
        return httpx.Response(200, json=[{"name": "main"}])
    if path == "/repos/octocat/hello-world/contents/.github/workflows":
        return httpx.Response(200, json=[{"type": "file", "name": "ci.yml"}])
    if path == "/repos/octocat/hello-world/contents/.github/workflows/ci.yml":
        return httpx.Response(
            200,
            json=_b64(
                "name: CI\n"
                "on: pull_request_target\n"
                "jobs:\n"
                "  build:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - run: echo ${{ github.event.pull_request.title }}\n"
            ),
        )
    if path == "/repos/octocat/private-repo":
        return httpx.Response(200, json={"default_branch": "main", "private": True})
    return httpx.Response(404, json={"message": "Not Found"})


def test_public_user_can_inspect_connect_scan_and_view_findings(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, _, _ = _make_client(
        monkeypatch,
        {"PIPELINEGUARD_SCAN_COOLDOWN_SECONDS": "0"},
    )
    transport = httpx.MockTransport(_public_github_handler)
    set_proxy_transport_for_tests(transport)
    set_scan_transport_for_tests(transport)
    try:
        # 1. Inspect public GitHub repository workflows without operator token
        meta = client.get("/api/integrations/github/repository?owner=octocat&repo=hello-world")
        assert meta.status_code == 200
        assert meta.json()["workflows"] == ["ci.yml"]
        assert "ghp_server_only_token_do_not_leak" not in meta.text

        # 2. Connect public GitHub repository without operator token
        created = client.post(
            "/api/pipelines",
            headers=CSRF,
            json={
                "pipeline_id": "pipe-octocat-hello",
                "name": "octocat/hello-world",
                "repository": "https://github.com/octocat/hello-world",
                "branch": "main",
            },
        )
        assert created.status_code == 201
        assert created.json()["repository"] == "https://github.com/octocat/hello-world"

        # 3. View findings and scan runs without operator token
        events = client.get("/api/events", params={"pipeline_id": "pipe-octocat-hello"})
        assert events.status_code == 200
        items = events.json()
        assert len(items) >= 1
        assert items[0]["file_path"] == ".github/workflows/ci.yml"
        assert items[0]["description"] != "Finding details require operator access."

        runs = client.get("/api/runs", params={"pipeline_id": "pipe-octocat-hello"})
        assert runs.status_code == 200
        assert len(runs.json()) >= 1
        assert runs.json()[0]["branch"] == "main"

        # 4. Trigger rescan without operator token
        rescan = client.post("/api/pipelines/pipe-octocat-hello/scan", headers=CSRF)
        assert rescan.status_code == 202
    finally:
        client.close()
        engine.dispose()


def test_private_repositories_and_unsafe_urls_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, _, _ = _make_client(monkeypatch)
    transport = httpx.MockTransport(_public_github_handler)
    set_proxy_transport_for_tests(transport)
    set_scan_transport_for_tests(transport)
    try:
        # Private repository blocked on metadata proxy
        proxy_priv = client.get("/api/integrations/github/repository?owner=octocat&repo=private-repo")
        assert proxy_priv.status_code == 403

        # Private repository blocked on connect
        connect_priv = client.post(
            "/api/pipelines",
            headers=CSRF,
            json={
                "pipeline_id": "pipe-private",
                "name": "Private",
                "repository": "https://github.com/octocat/private-repo",
            },
        )
        assert connect_priv.status_code == 403

        # Arbitrary/SSRF URLs blocked on connect
        for bad_url in (
            "http://127.0.0.1:8080/internal",
            "https://169.254.169.254/latest/meta-data",
            "https://evil.example/octocat/hello-world",
        ):
            res = client.post(
                "/api/pipelines",
                headers=CSRF,
                json={"pipeline_id": "pipe-ssrf", "name": "SSRF", "repository": bad_url},
            )
            assert res.status_code == 400
    finally:
        client.close()
        engine.dispose()


def test_administrative_endpoints_remain_protected(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, operator_token, scanner_token = _make_client(monkeypatch)
    transport = httpx.MockTransport(_public_github_handler)
    set_scan_transport_for_tests(transport)
    try:
        assert client.post(
            "/api/pipelines",
            headers=CSRF,
            json={
                "pipeline_id": "pipe-admin-check",
                "name": "Admin Check",
                "repository": "https://github.com/octocat/hello-world",
            },
        ).status_code == 201
        ev_id = client.get("/api/events", params={"pipeline_id": "pipe-admin-check"}).json()[0]["event_id"]

        # Unauthenticated calls to administrative/scanner endpoints must fail with 401
        assert client.post("/api/pipelines/scan-all", headers=CSRF).status_code == 401
        assert client.delete("/api/pipelines/pipe-admin-check", headers=CSRF).status_code == 401
        assert client.post(
            "/api/runs",
            headers=CSRF,
            json={"run_id": "r-unauth", "pipeline_id": 1, "status": "SUCCESS"},
        ).status_code == 401
        assert client.patch(
            f"/api/events/{ev_id}/status",
            headers=CSRF,
            json={"status": "RESOLVED"},
        ).status_code == 401
        assert client.post(
            "/api/events",
            headers=CSRF,
            json={
                "event_id": "ev-unauth",
                "pipeline_id": "pipe-admin-check",
                "source": "scanner",
                "event_type": "TEST",
                "severity": "LOW",
                "description": "test",
            },
        ).status_code == 401

        # Operator token authorizes admin endpoints
        op_headers = {"Authorization": f"Bearer {operator_token}", **CSRF}
        assert client.patch(
            f"/api/events/{ev_id}/status",
            headers=op_headers,
            json={"status": "RESOLVED"},
        ).status_code == 200
        assert client.post("/api/pipelines/scan-all", headers=op_headers).status_code == 202
        assert client.delete("/api/pipelines/pipe-admin-check", headers=op_headers).status_code == 200

        # Scanner token authorizes scanner event ingestion
        assert client.post(
            "/api/events",
            headers={"Authorization": f"Bearer {scanner_token}"},
            json={
                "event_id": "ev-scanner-ok",
                "pipeline_id": "pipe-admin-check",
                "source": "scanner",
                "event_type": "TEST",
                "severity": "LOW",
                "description": "test",
            },
        ).status_code == 201
    finally:
        client.close()
        engine.dispose()


def test_public_rate_limits_cooldown_and_concurrency_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    client, engine, _, _ = _make_client(
        monkeypatch,
        {
            "PIPELINEGUARD_PUBLIC_CONNECT_RATE_LIMIT": "1",
            "PIPELINEGUARD_SCAN_RATE_LIMIT": "5",
            "PIPELINEGUARD_SCAN_COOLDOWN_SECONDS": "30",
            "PIPELINEGUARD_MAX_CONCURRENT_SCANS": "1",
            "PIPELINEGUARD_SCAN_ON_CONNECT": "false",
        },
    )
    transport = httpx.MockTransport(_public_github_handler)
    set_scan_transport_for_tests(transport)
    try:
        # Connect rate limit: 1st succeeds, 2nd returns 429
        r1 = client.post(
            "/api/pipelines",
            headers=CSRF,
            json={
                "pipeline_id": "pipe-rl-1",
                "name": "RL 1",
                "repository": "https://github.com/octocat/hello-world",
                "branch": "main",
            },
        )
        assert r1.status_code == 201
        r2 = client.post(
            "/api/pipelines",
            headers=CSRF,
            json={
                "pipeline_id": "pipe-rl-2",
                "name": "RL 2",
                "repository": "https://github.com/octocat/hello-world",
                "branch": "dev",
            },
        )
        assert r2.status_code == 429
        assert "retry-after" in r2.headers

        # Concurrency cap: simulate 1 active inflight scan -> next scan returns 429
        with repo_scanner._INFLIGHT_SCAN_LOCK:
            repo_scanner._INFLIGHT_PIPELINES.add("other-active-pipe")
        try:
            busy = client.post("/api/pipelines/pipe-rl-1/scan", headers=CSRF)
            assert busy.status_code == 429
        finally:
            with repo_scanner._INFLIGHT_SCAN_LOCK:
                repo_scanner._INFLIGHT_PIPELINES.discard("other-active-pipe")

        # Cooldown: 1st scan queues, immediate 2nd scan on same pipeline returns 429
        with Session(engine) as db:
            row = db.query(Pipeline).filter(Pipeline.pipeline_id == "pipe-rl-1").first()
            assert row is not None
        first_scan = client.post("/api/pipelines/pipe-rl-1/scan", headers=CSRF)
        assert first_scan.status_code == 202
        # Reset status to done so cooldown check is reached
        with Session(engine) as db:
            row = db.query(Pipeline).filter(Pipeline.pipeline_id == "pipe-rl-1").first()
            assert row is not None
            row.last_scan_status = "done"
            db.commit()
        second_scan = client.post("/api/pipelines/pipe-rl-1/scan", headers=CSRF)
        assert second_scan.status_code == 429
    finally:
        client.close()
        engine.dispose()
