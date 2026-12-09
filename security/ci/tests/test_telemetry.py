"""Tests for Phase F runtime telemetry ingestion, webhook verification, and anomalies."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest

from security.ci import (
    CiFeatureDisabledError,
    GitHubTelemetryClient,
    RunTelemetrySnapshot,
    TelemetryConfig,
    WebhookReplayCache,
    analyze_telemetry,
    verify_github_webhook,
)


def _sign(secret: str, payload: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def test_webhook_hmac_replay_and_timestamp_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = TelemetryConfig(enabled=True, webhook_replay_window_seconds=300)
    cache = WebhookReplayCache()
    payload = b'{"action":"completed","workflow_run":{"id":42}}'
    secret = "whsec-unit-test-key"  # pragma: allowlist secret

    with pytest.raises(CiFeatureDisabledError):
        verify_github_webhook(
            payload_bytes=payload,
            signature_header="",
            delivery_id="d1",
            timestamp_epoch=1000,
            config=TelemetryConfig(enabled=False),
            replay_cache=cache,
        )

    monkeypatch.delenv("PIPELINEGUARD_WEBHOOK_SECRET", raising=False)
    missing_sec = verify_github_webhook(
        payload_bytes=payload,
        signature_header=_sign(secret, payload),
        delivery_id="d1",
        timestamp_epoch=1000,
        config=cfg,
        replay_cache=cache,
        now_epoch=1050,
    )
    assert not missing_sec.verified
    assert missing_sec.finding is not None and missing_sec.finding.rule_id == "PG-TL-006"

    monkeypatch.setenv("PIPELINEGUARD_WEBHOOK_SECRET", secret)
    bad_sig = verify_github_webhook(
        payload_bytes=payload,
        signature_header="sha256=deadbeef",
        delivery_id="d1",
        timestamp_epoch=1000,
        config=cfg,
        replay_cache=cache,
        now_epoch=1050,
    )
    assert not bad_sig.verified

    old_ts = verify_github_webhook(
        payload_bytes=payload,
        signature_header=_sign(secret, payload),
        delivery_id="d1",
        timestamp_epoch=500,
        config=cfg,
        replay_cache=cache,
        now_epoch=1050,
    )
    assert not old_ts.verified
    assert "replay window" in old_ts.reason

    valid = verify_github_webhook(
        payload_bytes=payload,
        signature_header=_sign(secret, payload),
        delivery_id="delivery-1",
        timestamp_epoch=1000,
        config=cfg,
        replay_cache=cache,
        now_epoch=1050,
    )
    assert valid.verified and valid.finding is None

    replayed = verify_github_webhook(
        payload_bytes=payload,
        signature_header=_sign(secret, payload),
        delivery_id="delivery-1",
        timestamp_epoch=1020,
        config=cfg,
        replay_cache=cache,
        now_epoch=1060,
    )
    assert not replayed.verified
    assert "Replayed" in replayed.reason


def test_github_telemetry_client_mock_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_test_token")
    seen_auth: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization", ""))
        if str(request.url).endswith("/99/logs"):
            return httpx.Response(200, content=b"step log line\n" + (b"x" * 200))
        return httpx.Response(404, text="not found")

    cfg = TelemetryConfig(
        enabled=True,
        github_api_base_url="https://api.github.example",
        max_log_bytes=64,
    )
    client = GitHubTelemetryClient(cfg, transport=httpx.MockTransport(_handler))
    logs = client.fetch_run_logs("acme", "pipelineguard", 99)
    assert seen_auth == ["Bearer ghs_test_token"]
    assert len(logs.encode("utf-8")) <= 64

    with pytest.raises(ValueError, match="Invalid repository"):
        client.fetch_run_logs("../evil", "repo", 1)

    with pytest.raises(httpx.HTTPStatusError):
        client.fetch_run_logs("acme", "pipelineguard", 404)


def test_telemetry_redaction_and_anomaly_boundaries() -> None:
    cfg = TelemetryConfig(
        enabled=True,
        max_duration_seconds=300.0,
        baseline_duration_seconds=100.0,
        duration_multiplier_threshold=2.5,
        max_cpu_percent=80.0,
        max_memory_mb=1024.0,
        allowed_outbound_hosts=("pypi.org",),
        allowed_commands=("pytest", "ruff"),
        protected_file_patterns=(".github/workflows/**", "*.tf"),
    )
    raw_pat = "ghp_" + ("A1b2C3d4E5" * 3) + "Zz9900"
    snap_ok = RunTelemetrySnapshot(
        repository="acme/app",
        run_id="10",
        job_name="test",
        log_text="Fetching https://pypi.org/simple/pytest/\nAll tests passed\n",
        duration_seconds=250.0,  # exactly 2.5 * 100.0 -> not strictly > threshold
        cpu_percent=80.0,
        memory_mb=1024.0,
        observed_commands=("pytest -q", "ruff check"),
        observed_hosts=("api.internal.example",),
        modified_files=("src/app.py",),
    )
    ok_res = analyze_telemetry(snap_ok, cfg, learned_hosts=("api.internal.example",))
    assert ok_res.findings == ()

    snap_bad = RunTelemetrySnapshot(
        repository="acme/app",
        run_id="11",
        job_name="build",
        log_text=(
            f"Leaked token GITHUB_TOKEN={raw_pat}\n"
            "Posting archive to https://exfil.attacker.example/upload\n"
        ),
        duration_seconds=251.0,
        cpu_percent=91.5,
        memory_mb=2048.0,
        observed_commands=("pytest -q", "nc -e /bin/sh"),
        observed_hosts=("raw.malicious.example",),
        modified_files=(".github/workflows/deploy.yml", "infra/main.tf"),
    )
    bad_res = analyze_telemetry(snap_bad, cfg)
    rule_ids = {f.rule_id for f in bad_res.findings}
    assert {"PG-TL-001", "PG-TL-002", "PG-TL-003", "PG-TL-004", "PG-TL-005"} <= rule_ids
    assert raw_pat not in bad_res.redacted_logs
    for f in bad_res.findings:
        assert raw_pat not in f.snippet
        assert raw_pat not in f.message
        assert raw_pat not in json.dumps(f.evidence)
