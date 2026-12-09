"""Tests for C1 RBAC role hierarchy, fail-closed config validation, timing-safe tokens, and middleware."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from security.access.config import (
    AccessConfigError,
    load_access_policy_file,
    validate_access_policy,
)
from security.access.middleware import AccessControlMiddleware, require_access
from security.access.models import AccessPrincipal, Role, role_satisfies
from security.access.rbac import AccessEvaluator, match_route_pattern, timing_safe_equal


def _token(suffix: str) -> str:
    return f"pgaccess_{suffix}_" + ("x9y8" * 5)


def _sample_policy_dict(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "enabled": True,
        "fail_closed_unmapped": True,
        "operations": {
            "pipelines:read": {"min_role": "viewer"},
            "events:triage": {"min_role": "analyst"},
            "pipelines:write": {"min_role": "operator"},
            "tokens:rotate": {"min_role": "admin"},
            "events:ingest": {"allowed_roles": ["scanner", "operator", "admin"]},
        },
        "route_operations": {
            "GET /api/pipelines": "pipelines:read",
            "POST /api/pipelines": "pipelines:write",
            "PATCH /api/events/*/status": "events:triage",
            "POST /api/events": "events:ingest",
        },
        "token_env_roles": {
            "PG_VIEWER_TOK": {"actor": "alice", "role": "viewer"},
            "PG_ANALYST_TOK": {"actor": "bob", "role": "analyst"},
            "PG_ADMIN_TOK": {"actor": "carol", "role": "admin"},
            "PG_SCANNER_TOK": "scanner",
        },
    }
    data.update(overrides)
    return data


def test_example_policy_loads_with_all_features_off() -> None:
    cfg = load_access_policy_file(Path("security/access/access_policy.example.yml"))
    assert cfg.enabled is False
    assert cfg.jit.enabled is False
    assert cfg.mfa.enabled is False


def test_malformed_access_config_fails_closed(tmp_path: Path) -> None:
    base = _sample_policy_dict()
    with pytest.raises(AccessConfigError, match="Unknown configuration"):
        validate_access_policy({**base, "extra": True})

    with pytest.raises(AccessConfigError, match="Unsupported role"):
        validate_access_policy({**base, "operations": {"x:y": {"min_role": "superuser"}}})

    with pytest.raises(AccessConfigError, match="unknown operation"):
        validate_access_policy({**base, "route_operations": {"GET /api/x": "missing:op"}})

    with pytest.raises(AccessConfigError, match="encryption_key_env_var"):
        validate_access_policy({**base, "mfa": {"enabled": True}})

    with pytest.raises(AccessConfigError, match="between 1 and 86400"):
        validate_access_policy({**base, "jit": {"enabled": True, "max_duration_seconds": 0}})

    bad_file = tmp_path / "bad_access.yml"
    bad_file.write_text("enabled: [broken", encoding="utf-8")
    with pytest.raises(AccessConfigError):
        load_access_policy_file(bad_file)


def test_role_hierarchy_scanner_isolation_and_downgrade() -> None:
    assert role_satisfies(Role.ADMIN, Role.VIEWER)
    assert role_satisfies(Role.OPERATOR, Role.ANALYST)
    assert not role_satisfies(Role.VIEWER, Role.ANALYST)
    assert not role_satisfies(Role.SCANNER, Role.VIEWER)
    assert role_satisfies(Role.SCANNER, Role.SCANNER)

    cfg = validate_access_policy(_sample_policy_dict())
    ev = AccessEvaluator(cfg)

    scanner_p = AccessPrincipal(actor="ci-bot", base_role=Role.SCANNER, auth_source="scanner")
    assert ev.authorize(scanner_p, "events:ingest").allowed is True
    assert ev.authorize(scanner_p, "pipelines:read").allowed is False
    assert ev.authorize(scanner_p, "events:triage").allowed is False

    # Downgraded role (viewer) loses triage/write/admin
    viewer_p = AccessPrincipal(actor="alice", base_role=Role.VIEWER, auth_source="rbac")
    assert ev.authorize(viewer_p, "pipelines:read").allowed is True
    assert ev.authorize(viewer_p, "events:triage").allowed is False
    assert ev.authorize(viewer_p, "pipelines:write").allowed is False
    assert ev.authorize(viewer_p, "unmapped:op").allowed is False

    # Legacy operator maps to operator, scanner to scanner
    assert ev.map_legacy_principal({"username": "ops", "role": "dashboard"}).base_role == Role.OPERATOR
    assert ev.map_legacy_principal({"role": "scanner"}).base_role == Role.SCANNER


def test_timing_safe_equal_and_token_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    tok_v = _token("v")
    tok_a = _token("a")
    monkeypatch.setenv("PG_VIEWER_TOK", tok_v)
    monkeypatch.setenv("PG_ADMIN_TOK", tok_a)

    assert timing_safe_equal(tok_v, tok_v) is True
    assert timing_safe_equal(tok_v, tok_v + "extra") is False
    assert timing_safe_equal("", tok_v) is False

    cfg = validate_access_policy(_sample_policy_dict())
    ev = AccessEvaluator(cfg)
    p = ev.resolve_bearer_token(tok_v)
    assert p is not None and p.actor == "alice" and p.base_role == Role.VIEWER
    assert ev.resolve_bearer_token("wrong-token") is None


def test_route_matcher_and_middleware_and_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    assert match_route_pattern("PATCH /api/events/*/status", "PATCH", "/api/events/EVT-1/status") is True
    assert match_route_pattern("PATCH /api/events/*/status", "GET", "/api/events/EVT-1/status") is False

    tok_v = _token("viewer")
    tok_a = _token("admin")
    tok_s = _token("scanner")
    monkeypatch.setenv("PG_VIEWER_TOK", tok_v)
    monkeypatch.setenv("PG_ADMIN_TOK", tok_a)
    monkeypatch.setenv("PG_SCANNER_TOK", tok_s)

    cfg = validate_access_policy(_sample_policy_dict())
    ev = AccessEvaluator(cfg)

    app = FastAPI()

    @app.get("/api/pipelines")
    def list_pipelines() -> dict[str, str]:
        return {"ok": "pipelines"}

    @app.post("/api/pipelines")
    def create_pipeline() -> dict[str, str]:
        return {"ok": "created"}

    @app.post("/api/events")
    def ingest_event() -> dict[str, str]:
        return {"ok": "ingested"}

    @app.post("/api/admin/rotate")
    def rotate_tokens(
        decision: object = pytest.importorskip("fastapi").Depends(require_access("tokens:rotate", ev)),
    ) -> dict[str, Any]:
        return {"ok": "rotated", "decision": str(decision)}

    app.add_middleware(AccessControlMiddleware, config=cfg, evaluator=ev)

    # Note: middleware rejects /api/admin/rotate when unmapped unless route_operations includes it or fail_closed_unmapped=False
    client = TestClient(app)
    assert client.get("/api/pipelines").status_code == 401
    assert client.get("/api/pipelines", headers={"Authorization": f"Bearer {tok_v}"}).status_code == 200
    assert client.post("/api/pipelines", headers={"Authorization": f"Bearer {tok_v}"}).status_code == 403
    assert client.post("/api/events", headers={"Authorization": f"Bearer {tok_s}"}).status_code == 200
    assert client.get("/api/pipelines", headers={"Authorization": f"Bearer {tok_s}"}).status_code == 403
    assert client.post("/api/admin/rotate", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 403
