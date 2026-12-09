"""Tests for GitHubActionsProvider and RollbackAction (mocked HTTP transport)."""

from __future__ import annotations

import json

import httpx
import pytest

from security.response.models import ActionKind, ActionOutcome, ResponseContext
from security.response.providers import (
    GitHubActionsProvider,
    GitHubApiSettings,
    RollbackAction,
    validate_api_base_url,
    validate_repository_slug,
    validate_workflow_identifier,
)


def _dummy_token() -> str:
    return "pgtest_" + ("a1b2" * 6)


def _make_context(**overrides: object) -> ResponseContext:
    defaults: dict[str, object] = {
        "event_id": "EVT-101",
        "repository": "acme/webapp",
        "severity": "CRITICAL",
        "pipeline_id": "PIPE-001",
        "run_id": 4242,
        "workflow_id": "ci.yml",
        "commit_sha": "abcdef1234567890",
        "workflow_path": ".github/workflows/ci.yml",
        "previous_release_tag": "v1.4.2",
        "target_environment": "production",
    }
    defaults.update(overrides)
    return ResponseContext(**defaults)  # type: ignore[arg-type]


def test_dry_run_never_calls_network() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(202)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=_dummy_token(),
            transport=httpx.MockTransport(handler),
        )
    )
    ctx = _make_context()

    res_cancel = provider.cancel_run_action().execute(ctx, dry_run=True)
    res_disable = provider.disable_workflow_action().execute(ctx, dry_run=True)
    res_rollback = provider.rollback_action().execute(ctx, dry_run=True)

    assert calls == []
    assert res_cancel.outcome == ActionOutcome.DRY_RUN
    assert res_disable.outcome == ActionOutcome.DRY_RUN
    assert res_rollback.outcome == ActionOutcome.DRY_RUN
    assert res_cancel.dry_run and res_disable.dry_run and res_rollback.dry_run


def test_cancel_and_disable_success_and_ghes_base_url() -> None:
    seen: list[tuple[str, str, str]] = []
    token = _dummy_token()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("authorization", "")))
        if request.url.path.endswith("/cancel"):
            return httpx.Response(202, json={"status": "cancelling"})
        if request.url.path.endswith("/disable"):
            return httpx.Response(204)
        return httpx.Response(404)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://ghes.internal.test/api/v3/",
            token=token,
            transport=httpx.MockTransport(handler),
        )
    )
    ctx = _make_context()

    cancel_res = provider.cancel_run_action().execute(ctx, dry_run=False)
    disable_res = provider.disable_workflow_action().execute(ctx, dry_run=False)

    assert cancel_res.outcome == ActionOutcome.EXECUTED
    assert cancel_res.http_status == 202
    assert disable_res.outcome == ActionOutcome.EXECUTED
    assert disable_res.http_status == 204
    assert seen[0][0] == "POST"
    assert seen[0][1] == "https://ghes.internal.test/api/v3/repos/acme/webapp/actions/runs/4242/cancel"
    assert seen[0][2] == f"Bearer {token}"
    assert seen[1][0] == "PUT"
    assert seen[1][1] == "https://ghes.internal.test/api/v3/repos/acme/webapp/actions/workflows/ci.yml/disable"


def test_rollback_deployments_and_workflow_dispatch_modes() -> None:
    bodies: list[dict[str, object]] = []
    urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        bodies.append(json.loads(request.content.decode("utf-8")))
        if request.url.path.endswith("/deployments"):
            return httpx.Response(201, json={"id": 99})
        return httpx.Response(204)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=_dummy_token(),
            transport=httpx.MockTransport(handler),
        )
    )
    ctx = _make_context()

    dep_res = provider.rollback_action(mode="deployments").execute(ctx, dry_run=False)
    disp_res = provider.rollback_action(mode="workflow_dispatch").execute(ctx, dry_run=False)

    assert dep_res.outcome == ActionOutcome.EXECUTED
    assert dep_res.http_status == 201
    assert bodies[0]["ref"] == "v1.4.2"
    assert bodies[0]["environment"] == "production"
    assert disp_res.outcome == ActionOutcome.EXECUTED
    assert disp_res.http_status == 204
    assert urls[1].endswith("/actions/workflows/ci.yml/dispatches")


@pytest.mark.parametrize(
    ("status_code", "headers", "expected_fragment"),
    [
        (401, {}, "401"),
        (403, {}, "403"),
        (404, {}, "404"),
        (429, {"Retry-After": "30"}, "429"),
        (502, {}, "502"),
    ],
)
def test_http_failure_classifications_and_token_redaction(
    status_code: int,
    headers: dict[str, str],
    expected_fragment: str,
) -> None:
    secret = _dummy_token()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            headers=headers,
            text=f"error upstream token={secret}",
        )

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=secret,
            transport=httpx.MockTransport(handler),
        )
    )
    res = provider.cancel_run_action().execute(_make_context(), dry_run=False)
    assert res.outcome == ActionOutcome.FAILED
    assert res.http_status == status_code
    assert expected_fragment in res.message
    assert secret not in res.message
    if status_code == 429:
        assert res.details["retry_after_seconds"] == 30


def test_timeout_and_transport_error_handled() -> None:
    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = GitHubActionsProvider(
        GitHubApiSettings(
            api_base_url="https://api.github.example",
            token=_dummy_token(),
            timeout_seconds=2.5,
            transport=httpx.MockTransport(raise_timeout),
        )
    )
    res = provider.cancel_run_action().execute(_make_context(), dry_run=False)
    assert res.outcome == ActionOutcome.FAILED
    assert "timed out" in res.message.lower()


def test_validation_edge_cases() -> None:
    with pytest.raises(ValueError):
        validate_api_base_url("http://api.github.example")
    with pytest.raises(ValueError):
        validate_api_base_url("https://user:pass@api.github.example")
    assert validate_api_base_url("http://127.0.0.1:8080", allow_insecure_http=True) == "http://127.0.0.1:8080"

    with pytest.raises(ValueError):
        validate_repository_slug("../evil")
    with pytest.raises(ValueError):
        validate_workflow_identifier("../../etc/passwd")
    with pytest.raises(ValueError):
        RollbackAction(
            GitHubActionsProvider(GitHubApiSettings(api_base_url="https://api.github.example")),
            mode="invalid",
        )

    provider = GitHubActionsProvider(GitHubApiSettings(api_base_url="https://api.github.example", token=""))
    missing_run = provider.cancel_run_action().execute(_make_context(run_id=None), dry_run=True)
    missing_wf = provider.disable_workflow_action().execute(_make_context(workflow_id=None), dry_run=True)
    bad_tag = provider.rollback_action().execute(_make_context(previous_release_tag="..bad"), dry_run=True)
    missing_token = provider.cancel_run_action().execute(_make_context(), dry_run=False)

    assert missing_run.outcome == ActionOutcome.FAILED
    assert missing_wf.outcome == ActionOutcome.FAILED
    assert bad_tag.outcome == ActionOutcome.FAILED
    assert missing_token.outcome == ActionOutcome.FAILED
    assert missing_token.action == ActionKind.CANCEL_RUN
