"""Local-only browser fixtures for real API and scan lifecycle checks."""

import base64
import os
import time

import httpx
import uvicorn
from app.auth import hash_password
from app.config import get_settings
from app.services.repo_scanner import set_scan_transport_for_tests
from seed import seed

WORKFLOW = """name: Checks
on: push
permissions: write-all
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@v5
      - run: echo ok
"""
scan_requests = 0


def github(request: httpx.Request) -> httpx.Response:
    global scan_requests
    path = request.url.path
    owner, name = path.split("/")[2:4]
    if "/branches/" in path:
        if owner == "motion-fixture" and name == "first":
            scan_requests += 1
            if scan_requests > 1:
                return httpx.Response(429, json={"message": "Rate limit exceeded"})
            time.sleep(3)
        return httpx.Response(200, json={"commit": {"sha": "a" * 40}})
    if path.endswith("/contents/.github/workflows"):
        return httpx.Response(200, json=[{"name": "check.yml", "type": "file"}])
    if path.endswith("/contents/.github/workflows/check.yml"):
        return httpx.Response(200, json={
            "encoding": "base64", "content": base64.b64encode(WORKFLOW.encode()).decode(),
        })
    if path.count("/") == 3:
        return httpx.Response(200, json={"private": False, "default_branch": "main"})
    return httpx.Response(404, json={"message": "No fixture file"})


if __name__ == "__main__":
    os.environ["PIPELINEGUARD_DASHBOARD_USERNAME"] = "motion-operator"
    os.environ["PIPELINEGUARD_DASHBOARD_PASSWORD_HASH"] = hash_password("motion-local-fixture")
    os.environ["PIPELINEGUARD_COOKIE_SECURE"] = "false"
    os.environ["PIPELINEGUARD_SCAN_ON_CONNECT"] = "true"
    get_settings.cache_clear()
    seed()
    set_scan_transport_for_tests(httpx.MockTransport(github))
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.environ.get("PG_VISUAL_PORT", "4186")), server_header=False, access_log=False)
