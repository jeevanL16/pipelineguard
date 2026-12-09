"""Tests for fail-closed policy loading, allowlists, cooldowns, rate limits, and idempotency."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from security.response.config import ResponseConfigError, load_policy_file, validate_policy_mapping
from security.response.engine import ResponseEngine
from security.response.models import ActionKind, ActionOutcome, ActionResult, ResponseContext


def _dummy_token() -> str:
    return "pgtest_" + ("m5n6" * 6)


def _base_policy(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "enabled": True,
        "dry_run": True,
        "github_api_base_url": "https://api.github.example",
        "token_env_var": "PG_TEST_GH_TOKEN",
        "evidence_dir": str(tmp_path / "evidence"),
        "allowed_repositories": ["acme/*"],
        "http_timeout_seconds": 5.0,
        "rollback_mode": "deployments",
        "allow_insecure_http": False,
        "cooldown_seconds": 60,
        "rate_limit_max_actions": 5,
        "rate_limit_window_seconds": 60,
        "severity_actions": {
            "CRITICAL": ["collect_forensics", "cancel_run", "disable_workflow"],
            "HIGH": ["cancel_run"],
            "MEDIUM": [],
        },
    }
    data.update(overrides)
    return data


def _ctx(**overrides: Any) -> ResponseContext:
    defaults: dict[str, Any] = {
        "event_id": "EVT-200",
        "repository": "acme/service-a",
        "severity": "HIGH",
        "run_id": 1001,
        "workflow_id": "deploy.yml",
        "commit_sha": "deadbeef1234",
        "workflow_path": ".github/workflows/deploy.yml",
    }
    defaults.update(overrides)
    return ResponseContext(**defaults)


def test_invalid_policy_configs_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ResponseConfigError, match="Unknown configuration"):
        validate_policy_mapping({**_base_policy(tmp_path), "unexpected_key": 1})

    with pytest.raises(ResponseConfigError, match="Unsupported severity"):
        validate_policy_mapping(_base_policy(tmp_path, severity_actions={"EXTREME": ["cancel_run"]}))

    with pytest.raises(ResponseConfigError, match="Unknown response action"):
        validate_policy_mapping(_base_policy(tmp_path, severity_actions={"HIGH": ["drop_database"]}))

    with pytest.raises(ResponseConfigError, match="Duplicate action"):
        validate_policy_mapping(_base_policy(tmp_path, severity_actions={"HIGH": ["cancel_run", "cancel_run"]}))

    with pytest.raises(ResponseConfigError, match="cooldown_seconds"):
        validate_policy_mapping(_base_policy(tmp_path, cooldown_seconds=-5))

    with pytest.raises(ResponseConfigError, match="rate_limit"):
        validate_policy_mapping(_base_policy(tmp_path, rate_limit_max_actions=5, rate_limit_window_seconds=0))

    with pytest.raises(ResponseConfigError, match="https"):
        validate_policy_mapping(_base_policy(tmp_path, github_api_base_url="http://api.github.example"))

    missing_file = tmp_path / "missing.yml"
    with pytest.raises(ResponseConfigError):
        load_policy_file(missing_file)

    bad_yaml = tmp_path / "bad.yml"
    bad_yaml.write_text("enabled: [unclosed", encoding="utf-8")
    with pytest.raises(ResponseConfigError):
        load_policy_file(bad_yaml)


def test_load_example_policy_file_is_off_and_dry_run() -> None:
    cfg = load_policy_file(Path("security/response/response_policy.example.yml"))
    assert cfg.enabled is False
    assert cfg.dry_run is True
    assert ActionKind.CANCEL_RUN in cfg.severity_actions["CRITICAL"]


def test_feature_flag_off_and_allowlist_enforcement(tmp_path: Path) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(202)

    disabled_cfg = validate_policy_mapping(_base_policy(tmp_path, enabled=False))
    disabled_engine = ResponseEngine(disabled_cfg, transport=httpx.MockTransport(handler))
    res_disabled = disabled_engine.handle_event(_ctx())
    assert [r.outcome for r in res_disabled] == [ActionOutcome.SKIPPED_DISABLED]
    assert calls == []

    empty_allow_cfg = validate_policy_mapping(_base_policy(tmp_path, allowed_repositories=[]))
    blocked_engine = ResponseEngine(empty_allow_cfg, transport=httpx.MockTransport(handler))
    res_blocked = blocked_engine.handle_event(_ctx())
    assert [r.outcome for r in res_blocked] == [ActionOutcome.BLOCKED_ALLOWLIST]
    assert calls == []

    other_repo = blocked_engine.handle_event(_ctx(repository="evil/fork"))
    assert [r.outcome for r in other_repo] == [ActionOutcome.BLOCKED_ALLOWLIST]


def test_live_requires_enabled_dry_run_false_and_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PG_TEST_GH_TOKEN", raising=False)
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(202)

    cfg = validate_policy_mapping(_base_policy(tmp_path, enabled=True, dry_run=False))
    engine = ResponseEngine(cfg, transport=httpx.MockTransport(handler))

    no_token_res = engine.handle_event(_ctx())
    assert no_token_res[0].outcome == ActionOutcome.BLOCKED_POLICY
    assert calls == []

    monkeypatch.setenv("PG_TEST_GH_TOKEN", _dummy_token())
    live_res = engine.handle_event(_ctx())
    assert live_res[0].outcome == ActionOutcome.EXECUTED
    assert len(calls) == 1


def test_idempotency_cooldown_and_rate_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_TEST_GH_TOKEN", _dummy_token())
    now = 1000.0
    events_audited: list[ActionResult] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202)

    cfg = validate_policy_mapping(
        _base_policy(
            tmp_path,
            dry_run=False,
            cooldown_seconds=100,
            rate_limit_max_actions=2,
            rate_limit_window_seconds=300,
        )
    )
    engine = ResponseEngine(
        cfg,
        transport=httpx.MockTransport(handler),
        clock=lambda: now,
        audit_sink=lambda res, _ctx: events_audited.append(res),
    )

    first = engine.handle_event(_ctx(event_id="EVT-1"))
    assert first[0].outcome == ActionOutcome.EXECUTED

    # Exact duplicate trigger -> skipped idempotency
    dup = engine.handle_event(_ctx(event_id="EVT-1"))
    assert dup[0].outcome == ActionOutcome.SKIPPED_DUPLICATE

    # Different event on same repo within cooldown -> skipped cooldown
    now += 10.0
    cool = engine.handle_event(_ctx(event_id="EVT-2"))
    assert cool[0].outcome == ActionOutcome.SKIPPED_COOLDOWN

    # After cooldown expires on same repo -> executes (2nd action in 300s window)
    now += 100.0
    second = engine.handle_event(_ctx(event_id="EVT-2"))
    assert second[0].outcome == ActionOutcome.EXECUTED

    # Different repo avoids cooldown, but hits sliding window limit of 2 actions per 300s
    limited = engine.handle_event(_ctx(event_id="EVT-3", repository="acme/service-b"))
    assert limited[0].outcome == ActionOutcome.SKIPPED_RATE_LIMIT

    # Verify PLANNED + EXECUTED + SKIPPED events were audited
    outcomes = [r.outcome for r in events_audited]
    assert ActionOutcome.PLANNED in outcomes
    assert outcomes.count(ActionOutcome.EXECUTED) == 2
