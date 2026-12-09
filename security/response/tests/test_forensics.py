"""Tests for ForensicCollector (hash integrity, write-once, redaction, mocked remote fetch)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import httpx

from security.response.forensics import ForensicCollector
from security.response.models import ActionOutcome, ResponseContext
from security.response.providers import GitHubActionsProvider, GitHubApiSettings


def _dummy_token() -> str:
    return "pgtest_" + ("z9y8" * 6)


def _make_context(tmp_path: Path) -> ResponseContext:
    wf_file = tmp_path / "sample.yml"
    wf_file.write_text("name: CI\non: push\n# Authorization: Bearer secret123456\n", encoding="utf-8")
    return ResponseContext(
        event_id="EVT-FORENSIC-1",
        repository="acme/webapp",
        severity="HIGH",
        run_id=777,
        commit_sha="0123456789abcdef0123456789abcdef01234567",
        workflow_path=".github/workflows/ci.yml",
        local_workflow_file=str(wf_file),
        local_run_logs=f"Step 1 failed with token={_dummy_token()}\n",
        trigger_metadata={"token": _dummy_token(), "rule": "PG-WF-001"},
    )


def test_forensics_dry_run_writes_immutable_hashed_bundle_without_network(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=_dummy_token(),
            transport=httpx.MockTransport(handler),
        )
    )
    collector = ForensicCollector(tmp_path / "evidence", github_provider=provider)
    ctx = _make_context(tmp_path)

    res = collector.execute(ctx, dry_run=True)

    assert calls == []
    assert res.outcome == ActionOutcome.DRY_RUN
    assert res.evidence_path is not None
    assert res.evidence_sha256 is not None

    bundle = Path(res.evidence_path)
    manifest_bytes = (bundle / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == res.evidence_sha256
    assert (bundle / "manifest.sha256").read_text(encoding="utf-8").startswith(res.evidence_sha256)

    manifest = json.loads(manifest_bytes.decode("utf-8"))
    for fname, meta in manifest["files"].items():
        actual_hash = hashlib.sha256((bundle / fname).read_bytes()).hexdigest()
        assert actual_hash == meta["sha256"]

    # Secret values must be scrubbed across every artifact in the bundle
    assert _dummy_token() not in (bundle / "run_logs.txt").read_text(encoding="utf-8")
    assert _dummy_token() not in (bundle / "event_metadata.json").read_text(encoding="utf-8")
    assert "secret123456" not in (bundle / "workflow_at_commit.yml").read_text(encoding="utf-8")

    # Write-once guard refuses second write for same bundle directory
    second = collector.execute(ctx, dry_run=True)
    assert second.outcome == ActionOutcome.FAILED
    assert "write-once" in second.message.lower()


def test_forensics_live_remote_fetch_populates_bundle(tmp_path: Path) -> None:
    token = _dummy_token()
    wf_yaml = "name: RemoteCI\non: [push]\n"
    encoded_wf = base64.b64encode(wf_yaml.encode("utf-8")).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/acme/webapp/actions/runs/777":
            return httpx.Response(200, json={"id": 777, "status": "completed", "token": token})
        if request.url.path == "/repos/acme/webapp/actions/runs/777/logs":
            return httpx.Response(200, text=f"build log line Authorization: Bearer {token}")
        if request.url.path == "/repos/acme/webapp/contents/.github/workflows/ci.yml":
            return httpx.Response(200, json={"content": encoded_wf})
        return httpx.Response(404)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=token,
            transport=httpx.MockTransport(handler),
        )
    )
    collector = ForensicCollector(tmp_path / "live_evidence", github_provider=provider)
    ctx = ResponseContext(
        event_id="EVT-FORENSIC-LIVE",
        repository="acme/webapp",
        severity="CRITICAL",
        run_id=777,
        commit_sha="0123456789abcdef0123456789abcdef01234567",
        workflow_path=".github/workflows/ci.yml",
    )

    res = collector.execute(ctx, dry_run=False)
    assert res.outcome == ActionOutcome.EXECUTED
    assert res.evidence_path is not None
    bundle = Path(res.evidence_path)
    assert (bundle / "workflow_at_commit.yml").read_text(encoding="utf-8") == wf_yaml
    logs_text = (bundle / "run_logs.txt").read_text(encoding="utf-8")
    assert token not in logs_text
    assert "[REDACTED]" in logs_text
    meta = json.loads((bundle / "event_metadata.json").read_text(encoding="utf-8"))
    assert meta["remote_run_metadata"]["token"] == "[REDACTED]"
