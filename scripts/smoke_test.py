"""Local or deployed end-to-end API and dashboard smoke verification script.

Supports:
  1. Against a running server:
       python scripts/smoke_test.py --base-url http://127.0.0.1:8000
  2. Self-contained local verification (temp SQLite DB + local uvicorn):
       python scripts/smoke_test.py --spawn-local
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess  # nosec B404 - local uvicorn test runner only with static argv
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pwdlib import PasswordHash

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run_smoke(base_url: str, *, username: str, password: str, scanner_token: str) -> None:
    parsed = urlsplit(base_url.rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"Unsupported base URL scheme/host: {base_url!r}")
    origin = f"{parsed.scheme}://{parsed.netloc}"

    with httpx.Client(base_url=origin, timeout=10.0, follow_redirects=False) as client:
        # 1. Health & robots.txt
        h = client.get("/api/health")
        _require(h.status_code == 200, f"/api/health returned {h.status_code}")
        health = h.json()
        _require(health.get("status") == "healthy", f"Unhealthy status: {health}")
        _require(health.get("version") == "1.0.0", f"Unexpected version: {health}")

        robots = client.get("/robots.txt")
        _require(robots.status_code == 200 and "Disallow: /app" in robots.text, "/robots.txt check failed")

        # 2. Unauthenticated rejection
        unauth = client.get("/api/pipelines")
        _require(unauth.status_code == 401, f"Expected 401 on unauthenticated /api/pipelines, got {unauth.status_code}")

        # 3. Operator cookie login + Settings > About
        csrf = {"Origin": origin, "X-PipelineGuard-CSRF": "1"}
        login_resp = client.post(
            "/api/auth/login",
            headers=csrf,
            json={"username": username, "password": password, "browser_session": True},
        )
        _require(login_resp.status_code == 200, f"Login failed: {login_resp.status_code}")

        about_resp = client.get("/api/settings/about")
        _require(about_resp.status_code == 200, f"/api/settings/about failed: {about_resp.status_code}")
        about = about_resp.json()
        _require(about["version"] == "1.0.0", f"About version mismatch: {about}")

        # 4. Pipeline creation (isolated synthetic slug), scoped event ingest + triage + cleanup
        pid = f"pipe-smoke-{secrets.token_hex(4)}"
        create_resp = client.post(
            "/api/pipelines",
            headers=csrf,
            json={"pipeline_id": pid, "name": "Smoke Verification", "branch": "main", "status": "ACTIVE"},
        )
        _require(create_resp.status_code == 201, f"Create pipeline returned {create_resp.status_code}")

        ev_id = f"EVT-SMOKE-{secrets.token_hex(4).upper()}"
        ev_resp = client.post(
            "/api/events",
            headers={"Authorization": f"Bearer {scanner_token}"},
            json={
                "event_id": ev_id,
                "pipeline_id": pid,
                "source": "workflow",
                "event_type": "PG-WF-004",
                "severity": "HIGH",
                "risk_score": 78,
                "description": "Missing explicit permissions block in workflow",
                "file_path": ".github/workflows/ci.yml",
                "line_number": 3,
                "code_snippet": "on: [push]",
            },
        )
        _require(ev_resp.status_code == 201, f"Event ingest returned {ev_resp.status_code}")

        list_resp = client.get(f"/api/events?pipeline_id={pid}&limit=10&offset=0")
        _require(list_resp.status_code == 200, f"List events returned {list_resp.status_code}")
        _require(list_resp.headers.get("x-total-count") == "1", f"Missing X-Total-Count header: {list_resp.headers}")
        events = list_resp.json()
        _require(len(events) == 1 and events[0]["event_id"] == ev_id, f"Unexpected events payload: {events}")

        patch_resp = client.patch(
            f"/api/events/{ev_id}/status",
            headers=csrf,
            json={"status": "RESOLVED"},
        )
        _require(
            patch_resp.status_code == 200 and patch_resp.json()["status"] == "RESOLVED",
            f"Patch status failed: {patch_resp.status_code}",
        )

        del_resp = client.delete(f"/api/pipelines/{pid}", headers=csrf)
        _require(del_resp.status_code == 200, f"Cleanup DELETE returned {del_resp.status_code}")

        print(f"SMOKE_TEST_OK: url={origin} version={about['version']} sha={about['commit_sha']} pipeline={pid}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Running backend/edge URL")
    parser.add_argument(
        "--spawn-local",
        action="store_true",
        help="Launch temporary local uvicorn + temp SQLite DB for self-contained smoke verification",
    )
    args = parser.parse_args(argv)

    if not args.spawn_local:
        username = os.environ.get("PG_SMOKE_USERNAME", "operator")
        password = os.environ.get("PG_SMOKE_PASSWORD", "")
        scanner_token = os.environ.get("PG_SMOKE_SCANNER_TOKEN", "")
        if not password or not scanner_token:
            print("Set PG_SMOKE_PASSWORD and PG_SMOKE_SCANNER_TOKEN or pass --spawn-local", file=sys.stderr)
            return 2
        run_smoke(args.base_url, username=username, password=password, scanner_token=scanner_token)
        return 0

    port = _free_port()
    tmpdir = Path(tempfile.mkdtemp(prefix="pg_smoke_"))
    db_file = tmpdir / "smoke.db"
    password = secrets.token_urlsafe(20)
    jwt_secret = secrets.token_urlsafe(32)
    scanner_token = secrets.token_urlsafe(32)
    env = dict(os.environ)
    env.update(
        {
            "PYTHONPATH": f"{BACKEND_DIR}{os.pathsep}{REPO_ROOT}",
            "PIPELINEGUARD_ENV": "development",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
            "PIPELINEGUARD_SERVE_DASHBOARD": (
                "true" if (REPO_ROOT / "dashboard" / "dist" / "index.html").is_file() else "false"
            ),
            "PIPELINEGUARD_SCAN_ON_CONNECT": "false",
            "PIPELINEGUARD_DEMO_MODE": "false",
            "PIPELINEGUARD_ALLOWED_HOSTS": "127.0.0.1,localhost",
            "PIPELINEGUARD_ALLOWED_ORIGINS": f"http://127.0.0.1:{port}",
            "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
            "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": PasswordHash.recommended().hash(password),
            "PIPELINEGUARD_JWT_SECRET": jwt_secret,
            "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
            "DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
        }
    )

    proc = subprocess.Popen(  # nosec B603 - fixed local python -m uvicorn argv
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-server-header",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        ready = False
        for _ in range(40):
            if proc.poll() is not None:
                break
            try:
                resp = httpx.get(f"{base_url}/api/health", timeout=2.0)
                if resp.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        if not ready:
            err = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="replace")
            raise RuntimeError(f"Spawned uvicorn failed to become ready: {err[:500]}")

        run_smoke(base_url, username="operator", password=password, scanner_token=scanner_token)
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
