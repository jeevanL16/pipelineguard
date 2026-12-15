"""Tests for G3 /metrics, JSON logging + redaction, and hardened container/K8s configs."""

from __future__ import annotations

import json
import logging
import secrets
from pathlib import Path

import pytest
import yaml
from app.auth import hash_password
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.observability import classify_route_group, classify_status, configure_structured_logging
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://console.example.test"


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch: pytest.MonkeyPatch):
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def _obs_client(monkeypatch: pytest.MonkeyPatch, extra: dict[str, str]):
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
    }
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
    return TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000)), engine


def test_metrics_disabled_by_default_and_protected_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    c_off, e_off = _obs_client(monkeypatch, {})
    try:
        assert c_off.get("/metrics").status_code == 404
    finally:
        c_off.close()
        e_off.dispose()

    # Enabled without token fails closed (403)
    c_notok, e_notok = _obs_client(monkeypatch, {"PIPELINEGUARD_METRICS_ENABLED": "true"})
    try:
        assert c_notok.get("/metrics").status_code == 403
    finally:
        c_notok.close()
        e_notok.dispose()

    metrics_tok = "metrics-token-" + secrets.token_urlsafe(18)
    c_on, e_on = _obs_client(
        monkeypatch,
        {
            "PIPELINEGUARD_METRICS_ENABLED": "true",
            "PIPELINEGUARD_METRICS_TOKEN": metrics_tok,
        },
    )
    try:
        assert c_on.get("/metrics").status_code == 401
        assert c_on.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
        # Trigger a route with a path parameter to prove low-cardinality grouping
        c_on.get("/api/pipelines/some-user-supplied-id")
        res = c_on.get("/metrics", headers={"Authorization": f"Bearer {metrics_tok}"})
        assert res.status_code == 200
        body = res.text
        assert "pipelineguard_http_requests_total" in body
        assert "some-user-supplied-id" not in body
        assert 'route_group="/api/pipelines"' in body
    finally:
        c_on.close()
        e_on.dispose()

    assert classify_route_group("/unknown/random") == "/other"
    assert classify_status(302) == "3xx"
    assert classify_status(503) == "5xx"


def test_structured_json_logging_with_phase_e_redaction(capsys: pytest.CaptureFixture[str]) -> None:
    audit_log = logging.getLogger("pipelineguard.audit")
    orig_handlers = list(audit_log.handlers)
    orig_filters = list(audit_log.filters)
    try:
        audit_log.handlers.clear()
        configure_structured_logging(True)
        raw_secret = "ghp_" + ("Az09" * 9)
        audit_log.info("pipeline check failed token=%s", raw_secret)
        captured = capsys.readouterr()
        combined = captured.err + captured.out
        lines = [ln for ln in combined.splitlines() if "pipeline check failed" in ln]
        assert lines, "Expected formatted JSON log record on stdout/stderr"
        parsed = json.loads(lines[-1])
        assert raw_secret not in parsed["message"]
        assert "[REDACTED]" in parsed["message"]
    finally:
        audit_log.handlers[:] = orig_handlers
        audit_log.filters[:] = orig_filters


def test_docker_compose_and_k8s_hardening_invariants() -> None:
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (".env", "*.db", "*evidence*", "*.pem", "*.key"):
        assert pattern in dockerignore

    for df_name in ("Dockerfile.backend", "Dockerfile.dashboard"):
        df_text = (REPO_ROOT / "deploy" / "docker" / df_name).read_text(encoding="utf-8")
        assert "@sha256:" in df_text
        assert "HEALTHCHECK" in df_text
        assert "USER " in df_text

    compose = yaml.safe_load((REPO_ROOT / "deploy" / "docker" / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["networks"]["internal-net"]["internal"] is True
    for svc_name, svc in compose["services"].items():
        for port in svc.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"Compose port not loopback-bound on {svc_name}: {port}"
    assert ":?" in str(compose["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"])
    assert ":?" in str(compose["services"]["grafana"]["environment"]["GF_SECURITY_ADMIN_PASSWORD"])

    k8s_dir = REPO_ROOT / "deploy" / "k8s"
    for yml_file in sorted(k8s_dir.glob("*.yaml")):
        for doc in yaml.safe_load_all(yml_file.read_text(encoding="utf-8")):
            if not isinstance(doc, dict):
                continue
            assert doc.get("kind") != "Secret", "Real Secret manifests must not be committed to repo"
            if doc.get("kind") == "Deployment":
                pod_spec = doc["spec"]["template"]["spec"]
                assert pod_spec["securityContext"]["runAsNonRoot"] is True
                for container in pod_spec["containers"]:
                    sc = container["securityContext"]
                    assert sc["readOnlyRootFilesystem"] is True
                    assert sc["allowPrivilegeEscalation"] is False
                    assert "ALL" in sc["capabilities"]["drop"]
                    assert "limits" in container["resources"]
                    assert "readinessProbe" in container
                    assert "livenessProbe" in container
