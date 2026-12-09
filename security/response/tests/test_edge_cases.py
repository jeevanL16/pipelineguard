"""Additional B4 edge-case tests covering config overrides, forensics boundaries, redaction, and engine rollovers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from security.response.config import ResponseConfigError, load_policy_file, validate_policy_mapping
from security.response.engine import ResponseEngine
from security.response.forensics import ForensicCollector
from security.response.models import ActionKind, ActionOutcome, ResponseContext
from security.response.providers import GitHubActionsProvider, GitHubApiSettings
from security.response.redact import redact_mapping, redact_secrets


def _dummy_token() -> str:
    return "pgtest_" + ("edge" * 5)


def test_config_env_overrides_and_validation_edges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base: dict[str, Any] = {
        "enabled": True,
        "dry_run": True,
        "github_api_base_url": "https://api.github.example",
        "token_env_var": "PG_EDGE_TOKEN",
        "evidence_dir": str(tmp_path / "ev"),
        "allowed_repositories": ["acme/app"],
        "cooldown_seconds": 30,
        "rate_limit_max_actions": 2,
        "rate_limit_window_seconds": 60,
        "severity_actions": {"CRITICAL": ["collect_forensics", "rollback_release"]},
    }

    monkeypatch.setenv("PIPELINEGUARD_RESPONSE_GITHUB_API_URL", "https://ghes.edge.test/api/v3")
    monkeypatch.setenv("PIPELINEGUARD_RESPONSE_EVIDENCE_DIR", str(tmp_path / "override_ev"))
    cfg = validate_policy_mapping(base)
    assert cfg.github_api_base_url == "https://ghes.edge.test/api/v3"
    assert cfg.evidence_dir == str(tmp_path / "override_ev")

    monkeypatch.setenv("PIPELINEGUARD_RESPONSE_ENABLED", "maybe")
    with pytest.raises(ResponseConfigError, match="Environment variable"):
        validate_policy_mapping(base)
    monkeypatch.delenv("PIPELINEGUARD_RESPONSE_ENABLED", raising=False)
    monkeypatch.delenv("PIPELINEGUARD_RESPONSE_GITHUB_API_URL", raising=False)
    monkeypatch.delenv("PIPELINEGUARD_RESPONSE_EVIDENCE_DIR", raising=False)

    with pytest.raises(ResponseConfigError, match="boolean"):
        validate_policy_mapping({**base, "enabled": "yes"})
    with pytest.raises(ResponseConfigError, match="numeric"):
        validate_policy_mapping({**base, "http_timeout_seconds": True})
    with pytest.raises(ResponseConfigError, match="0.5 and 60.0"):
        validate_policy_mapping({**base, "http_timeout_seconds": 0.1})
    with pytest.raises(ResponseConfigError, match="rollback_mode"):
        validate_policy_mapping({**base, "rollback_mode": "force_push"})
    with pytest.raises(ResponseConfigError, match="token_env_var"):
        validate_policy_mapping({**base, "token_env_var": "lowercase_bad"})
    with pytest.raises(ResponseConfigError, match="Allowlist"):
        validate_policy_mapping({**base, "allowed_repositories": ["../repo"]})
    with pytest.raises(ResponseConfigError, match="evidence_dir"):
        validate_policy_mapping({**base, "evidence_dir": ""})

    not_dict = tmp_path / "list.yml"
    not_dict.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(ResponseConfigError, match="mapping"):
        load_policy_file(not_dict)

    oversized = tmp_path / "big.yml"
    oversized.write_text("#" * (260 * 1024), encoding="utf-8")
    with pytest.raises(ResponseConfigError, match="maximum allowed size"):
        load_policy_file(oversized)


def test_engine_unknown_severity_empty_severity_and_window_expiry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PG_EDGE_TOKEN", _dummy_token())
    now = 500.0

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"ok": True})

    cfg = validate_policy_mapping(
        {
            "enabled": True,
            "dry_run": False,
            "github_api_base_url": "https://api.github.example",
            "token_env_var": "PG_EDGE_TOKEN",
            "evidence_dir": str(tmp_path / "ev"),
            "allowed_repositories": ["acme/app"],
            "cooldown_seconds": 1,
            "rate_limit_max_actions": 1,
            "rate_limit_window_seconds": 10,
            "severity_actions": {
                "HIGH": ["rollback_release"],
                "LOW": [],
            },
        }
    )
    engine = ResponseEngine(cfg, transport=httpx.MockTransport(handler), clock=lambda: now)

    bad_sev = engine.handle_event(ResponseContext(event_id="E0", repository="acme/app", severity="BOGUS"))
    assert [r.outcome for r in bad_sev] == [ActionOutcome.BLOCKED_POLICY]

    empty_sev = engine.handle_event(ResponseContext(event_id="E1", repository="acme/app", severity="LOW"))
    assert empty_sev == []

    first = engine.handle_event(
        ResponseContext(
            event_id="E2",
            repository="acme/app",
            severity="HIGH",
            previous_release_tag="v1.0.0",
            target_environment="prod",
        )
    )
    assert [r.action for r in first] == [ActionKind.ROLLBACK_RELEASE]
    assert first[0].outcome == ActionOutcome.EXECUTED

    # Window advance past 10s clears expired timestamp and allows another action
    now += 15.0
    second = engine.handle_event(
        ResponseContext(
            event_id="E3",
            repository="acme/app",
            severity="HIGH",
            previous_release_tag="v1.0.1",
            target_environment="prod",
        )
    )
    assert second[0].outcome == ActionOutcome.EXECUTED


def test_forensics_zip_logs_warnings_and_redaction_structures(tmp_path: Path) -> None:
    token = _dummy_token()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/logs"):
            return httpx.Response(200, content=b"PK\x03\x04binary-zip-content")
        return httpx.Response(404)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=token,
            transport=httpx.MockTransport(handler),
        )
    )
    collector = ForensicCollector(tmp_path / "ev_zip", github_provider=provider)
    ctx = ResponseContext(
        event_id="EVT-ZIP",
        repository="acme/app",
        severity="HIGH",
        run_id=88,
        commit_sha="not-a-hex-sha",
        workflow_path=".github/workflows/ci.yml",
    )
    res = collector.execute(ctx, dry_run=False)
    assert res.outcome == ActionOutcome.EXECUTED
    assert res.evidence_path is not None
    assert "run_logs.zip" in res.details["files"]
    assert any("Invalid commit_sha" in w for w in res.details["warnings"])

    assert redact_secrets(None) == ""
    scrubbed = redact_mapping(
        {
            "nested": [{"authorization": "Bearer " + token}, ("keep-me", "token=" + token)],
        },
        extra_secrets=(token,),
    )
    assert scrubbed["nested"][0]["authorization"] == "[REDACTED]"
    assert scrubbed["nested"][1][0] == "keep-me"
    assert token not in scrubbed["nested"][1][1]


def test_transport_connect_error_and_dispatch_missing_workflow(tmp_path: Path) -> None:
    def fail_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=_dummy_token(),
            transport=httpx.MockTransport(fail_connect),
        )
    )
    ctx = ResponseContext(
        event_id="EVT-CONN",
        repository="acme/app",
        severity="HIGH",
        run_id=99,
        previous_release_tag="v1.0.0",
        target_environment="prod",
        workflow_id=None,
    )
    conn_res = provider.cancel_run_action().execute(ctx, dry_run=False)
    assert conn_res.outcome == ActionOutcome.FAILED
    assert "ConnectError" in conn_res.message

    disp_missing = provider.rollback_action(mode="workflow_dispatch").execute(ctx, dry_run=True)
    assert disp_missing.outcome == ActionOutcome.FAILED
