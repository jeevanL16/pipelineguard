"""Tests for public API response redaction across findings, audit logs, and scan errors."""

from __future__ import annotations

import json
import logging
import secrets

import pytest
from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app
from app.models.audit_log import AuditLog
from app.models.pipeline import Pipeline
from app.models.security_event import SecurityEvent
from app.observability import configure_structured_logging
from fastapi.testclient import TestClient
from security.secrets.protection.redact import redact_secret_data, redact_secret_text
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ORIGIN = "https://console.example.test"
CSRF = {"Origin": ORIGIN, "X-PipelineGuard-CSRF": "1"}


@pytest.fixture
def api_env(monkeypatch: pytest.MonkeyPatch):
    operator_token = secrets.token_urlsafe(32)
    scanner_token = secrets.token_urlsafe(32)
    env = {
        "PIPELINEGUARD_ENV": "production",
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_SERVE_DASHBOARD": "false",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.test",
        "PIPELINEGUARD_ALLOWED_ORIGINS": ORIGIN,
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": operator_token,
        "PIPELINEGUARD_SCANNER_API_TOKEN": scanner_token,
        "DATABASE_URL": "postgresql+psycopg2://test:test@127.0.0.1:5432/pipelineguard_test",
        "PIPELINEGUARD_SCAN_ON_CONNECT": "false",
        "PIPELINEGUARD_INGEST_SCAN_ENABLED": "false",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    app = create_app()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 40000))
    try:
        yield client, engine, operator_token, scanner_token
    finally:
        client.close()
        engine.dispose()
        get_settings.cache_clear()


def _synthetic_samples() -> dict[str, str]:
    """Build synthetic credential-like strings at runtime to avoid static secret patterns."""
    return {
        "aws_akia": "AKIA" + "1234567890ABCDEF",
        "aws_asia": "ASIA" + "FEDCBA0987654321",
        "github_pat_classic": "ghp_" + "a1B2c3D4e5F6g7H8",
        "github_pat_fine": "github_pat_" + "11AA22BB33CC44DD",
        "stripe_live": "sk_live_" + "9988776655443322",
        "slack_bot": "xoxb-" + "12345678-abcdefgh",
        "slack_webhook": "https://hooks.slack.com" + "/services/T00TEST00/B00TEST00/XyZ12345",
        "pem_header": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "bearer_val": "Bearer " + "synth-bearer-token-9988",
        "basic_val": "Basic " + "dXNlcjpzdXBlcnNlY3JldA==",
    }


def test_redactor_handles_known_tokens_bearer_kv_and_nested_data() -> None:
    samples = _synthetic_samples()
    for label, secret_val in samples.items():
        redacted = redact_secret_text(f"Leaked {label}: {secret_val} during step")
        assert secret_val not in redacted, f"{label} leaked after redaction"
        assert "[REDACTED]" in redacted

    kv_text = (
        "password=synth_pw_123 api_key='synth_key_456' "
        'x-vault-token:"hvs.synthVaultTok" secret=synth_sec_789'
    )
    redacted_kv = redact_secret_text(kv_text)
    for raw in ("synth_pw_123", "synth_key_456", "hvs.synthVaultTok", "synth_sec_789"):
        assert raw not in redacted_kv

    assert redact_secret_text(redacted_kv) == redacted_kv

    json_text = json.dumps(
        {
            "token": "synth_json_tok_1",
            "nested": {
                "password": "synth_json_pw_2",
                "api_key": "synth_json_key_3",
                "status": "OPEN",
            },
        }
    )
    redacted_json = redact_secret_text(json_text)
    for raw in ("synth_json_tok_1", "synth_json_pw_2", "synth_json_key_3"):
        assert raw not in redacted_json
    assert '"status": "OPEN"' in redacted_json

    structured = {
        "pipeline_id": "pipe-1",
        "token": "raw-direct-token-val",
        "access_token": "raw-access-token-val",
        "details": [
            {
                "password": "raw-nested-password",
                "client_secret": "raw-client-secret",
                "message": f"Auth {samples['bearer_val']}",
            },
            f"key={samples['github_pat_classic']}",
        ],
        "count": 3,
        "enabled": True,
    }
    redacted_struct = redact_secret_data(structured)
    assert redacted_struct["pipeline_id"] == "pipe-1"
    assert redacted_struct["token"] == "[REDACTED]"
    assert redacted_struct["access_token"] == "[REDACTED]"
    assert redacted_struct["details"][0]["password"] == "[REDACTED]"
    assert redacted_struct["details"][0]["client_secret"] == "[REDACTED]"
    assert "synth-bearer-token-9988" not in redacted_struct["details"][0]["message"]
    assert samples["github_pat_classic"] not in redacted_struct["details"][1]
    assert redacted_struct["count"] == 3
    assert redacted_struct["enabled"] is True
    assert redact_secret_data(redacted_struct) == redacted_struct


def test_redactor_preserves_legitimate_non_sensitive_text() -> None:
    legitimate_strings = [
        "Unpinned action actions/checkout@v4 in .github/workflows/ci.yml",
        "Workflow grants write-all permissions on pull_request_target",
        "False positive verified after token rotation review",
        "GitHub API rate limit exceeded (HTTP 429); retry shortly.",
        "Commit abc123def456 checked out branch feature/security-audit",
    ]
    for text in legitimate_strings:
        assert redact_secret_text(text) == text


def test_redactor_scrubs_quoted_multiword_values_and_multiline_pem_blocks() -> None:
    # Exact regression cases for quoted multiword values (double and single quotes)
    assert redact_secret_text('password="my secret phrase"') == "password=[REDACTED]"
    assert redact_secret_text('token="example token with spaces"') == "token=[REDACTED]"
    assert redact_secret_text("password='my secret phrase'") == "password=[REDACTED]"
    assert redact_secret_text("token='example token with spaces'") == "token=[REDACTED]"

    mixed_kv = (
        'password="my secret phrase" and token=\'example token with spaces\' '
        '{"api_key": "multi word api key"}'
    )
    redacted_kv = redact_secret_text(mixed_kv)
    for leaked_part in (
        "my secret phrase",
        "secret phrase",
        "example token with spaces",
        "token with spaces",
        "multi word api key",
    ):
        assert leaked_part not in redacted_kv
    assert redact_secret_text(redacted_kv) == redacted_kv

    # Exact regression cases for multi-line PEM private key blocks
    for key_type in ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "OPENSSH PRIVATE KEY"):
        pem = (
            f"prefix-line\n"
            f"-----BEGIN {key_type}-----\n"
            f"MIIBVQIBADANBgkqhkiG9w0BAQEFAASC\n"
            f"BODY_LINE_2_SECRET_MATERIAL\n"
            f"-----END {key_type}-----\n"
            f"suffix-line"
        )
        redacted_pem = redact_secret_text(pem)
        assert redacted_pem == "prefix-line\n[REDACTED]\nsuffix-line"
        assert "BEGIN" not in redacted_pem
        assert "END" not in redacted_pem
        assert "MIIBVQIBADANBgkqhkiG9w0BAQEFAASC" not in redacted_pem
        assert "BODY_LINE_2_SECRET_MATERIAL" not in redacted_pem
        assert redact_secret_text(redacted_pem) == redacted_pem

    # Incomplete PEM private-key blocks without matching END markers
    incomplete_cases = [
        (
            "Error: -----BEGIN PRIVATE KEY-----\nINCOMPLETE_PRIVATE_BODY_12345\nMore private data",
            "Error: [REDACTED]",
            ("INCOMPLETE_PRIVATE_BODY_12345", "More private data"),
        ),
        (
            "Key failure: -----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA_INCOMPLETE\nSecond line",
            "Key failure: [REDACTED]",
            ("MIIEowIBAAKCAQEA_INCOMPLETE", "Second line"),
        ),
        (
            "SSH leak: -----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjE_INCOMPLETE\nTrailing",
            "SSH leak: [REDACTED]",
            ("b3BlbnNzaC1rZXktdjE_INCOMPLETE", "Trailing"),
        ),
    ]
    for raw_text, expected, leaked_tokens in incomplete_cases:
        redacted = redact_secret_text(raw_text)
        assert redacted == expected
        for tok in leaked_tokens:
            assert tok not in redacted
        assert "BEGIN" not in redacted
        assert redact_secret_text(redacted) == redacted

    # Escaped quotes and multiple private-key blocks in a single text
    escaped_kv = 'password="my \\"escaped\\" secret" token=\'single \\\'escaped\\\' val\''
    redacted_escaped = redact_secret_text(escaped_kv)
    assert "escaped" not in redacted_escaped
    assert redact_secret_text(redacted_escaped) == redacted_escaped

    multi_pem = (
        "first-safe\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "FIRST_KEY_BODY_SECRET\n"
        "-----END RSA PRIVATE KEY-----\n"
        "middle-safe\n"
        "-----BEGIN EC PRIVATE KEY-----\n"
        "SECOND_KEY_BODY_SECRET\n"
        "-----END EC PRIVATE KEY-----\n"
        "last-safe"
    )
    redacted_multi = redact_secret_text(multi_pem)
    assert redacted_multi == "first-safe\n[REDACTED]\nmiddle-safe\n[REDACTED]\nlast-safe"
    assert redact_secret_text(redacted_multi) == redacted_multi

    # Incomplete PEM block must not consume across a subsequent independent BEGIN marker
    followed_by_cert = (
        "Error: -----BEGIN PRIVATE KEY-----\nINCOMPLETE_BODY\n"
        "-----BEGIN CERTIFICATE-----\nPUBLIC_CERT_BODY\n-----END CERTIFICATE-----"
    )
    redacted_followed = redact_secret_text(followed_by_cert)
    assert "INCOMPLETE_BODY" not in redacted_followed
    assert "-----BEGIN CERTIFICATE-----\nPUBLIC_CERT_BODY\n-----END CERTIFICATE-----" in redacted_followed
    assert redact_secret_text(redacted_followed) == redacted_followed


def test_legacy_stored_records_redacted_without_mutating_database(api_env) -> None:
    client, engine, operator_token, scanner_token = api_env
    samples = _synthetic_samples()
    operator_hdr = {"Authorization": f"Bearer {operator_token}", **CSRF}
    scanner_hdr = {"Authorization": f"Bearer {scanner_token}"}

    raw_desc = (
        f"Legacy exposure: {samples['aws_akia']} and {samples['bearer_val']} "
        f'payload={{"api_key": "legacy_json_api_key_1"}}'
    )
    raw_snippet = f"export GH_TOKEN={samples['github_pat_fine']}\npassword=legacy_db_pw_1"
    raw_reason = (
        f"Triaged after leak {samples['slack_webhook']} with "
        f'token=legacy_audit_tok_1 and {{"secret": "legacy_audit_sec_2"}}'
    )
    raw_actor = f"bot token={samples['stripe_live']}"
    raw_scan_error = (
        f"Clone failed with Authorization: {samples['basic_val']} "
        f"and {samples['pem_header']}"
    )

    normal_desc = "Unpinned action actions/checkout@v4 in .github/workflows/deploy.yml"
    normal_snippet = "uses: actions/checkout@v4"
    normal_reason = "Verified safe by security review"
    normal_scan_error = "No CI files found"

    with Session(engine) as db:
        p_secret = Pipeline(
            pipeline_id="pipe-legacy-secret",
            name="Legacy Secret Pipe",
            repository="https://github.com/acme/legacy-secret",
            branch="main",
            status="ACTIVE",
            last_scan_status="failed",
            last_scan_files=2,
            last_scan_ref="112233445566",
            last_scan_error=raw_scan_error,
            is_demo=False,
        )
        p_normal = Pipeline(
            pipeline_id="pipe-legacy-normal",
            name="Legacy Normal Pipe",
            repository="https://github.com/acme/legacy-normal",
            branch="release",
            status="ACTIVE",
            last_scan_status="done",
            last_scan_files=4,
            last_scan_ref="aabbccddeeff",
            last_scan_error=normal_scan_error,
            is_demo=False,
        )
        p_queued_stale_err = Pipeline(
            pipeline_id="pipe-queued-stale-err",
            name="Queued Stale Err",
            repository="https://github.com/acme/queued-err",
            branch="main",
            status="ACTIVE",
            last_scan_status="queued",
            last_scan_error=raw_scan_error,
            is_demo=False,
        )
        db.add_all([p_secret, p_normal, p_queued_stale_err])

        ev_secret = SecurityEvent(
            event_id="EVT-LEGACY-SECRET",
            pipeline_id="pipe-legacy-secret",
            source="secrets",
            event_type="SECRET_EXPOSURE",
            severity="CRITICAL",
            risk_score=95,
            status="OPEN",
            description=raw_desc,
            file_path=".github/workflows/build.yml",
            line_number=42,
            code_snippet=raw_snippet,
            fingerprint="fp-legacy-secret",
            commit_sha="deadbeef1234",
            is_demo=False,
        )
        ev_normal = SecurityEvent(
            event_id="EVT-LEGACY-NORMAL",
            pipeline_id="pipe-legacy-normal",
            source="workflow",
            event_type="PG-WF-001",
            severity="MEDIUM",
            risk_score=55,
            status="OPEN",
            description=normal_desc,
            file_path=".github/workflows/deploy.yml",
            line_number=12,
            code_snippet=normal_snippet,
            fingerprint="fp-legacy-normal",
            commit_sha="cafe12345678",
            is_demo=False,
        )
        db.add_all([ev_secret, ev_normal])
        db.flush()

        log_secret = AuditLog(
            event_id="EVT-LEGACY-SECRET",
            previous_status="OPEN",
            new_status="INVESTIGATING",
            actor=raw_actor,
            reason=raw_reason,
            is_demo=False,
        )
        log_normal = AuditLog(
            event_id="EVT-LEGACY-NORMAL",
            previous_status="OPEN",
            new_status="RESOLVED",
            actor="operator",
            reason=normal_reason,
            is_demo=False,
        )
        db.add_all([log_secret, log_normal])
        db.commit()
        legacy_log_id = log_secret.id

    # 1. Public (unauthenticated) API responses redact secrets while exposing public finding/repo fields
    pub_events = {e["event_id"]: e for e in client.get("/api/events").json()}
    pub_sec = pub_events["EVT-LEGACY-SECRET"]
    for hidden in (
        samples["aws_akia"],
        "synth-bearer-token-9988",
        "legacy_json_api_key_1",
        samples["github_pat_fine"],
        "legacy_db_pw_1",
    ):
        assert hidden not in pub_sec["description"]
        assert hidden not in (pub_sec["code_snippet"] or "")
    assert pub_sec["file_path"] == ".github/workflows/build.yml"
    assert pub_sec["severity"] == "CRITICAL"
    assert pub_sec["risk_score"] == 95

    pub_logs = {entry["event_id"]: entry for entry in client.get("/api/audit-logs").json()}
    assert pub_logs["EVT-LEGACY-SECRET"]["actor"] == "operator"
    assert pub_logs["EVT-LEGACY-SECRET"]["reason"] is None

    pub_pipes = {p["pipeline_id"]: p for p in client.get("/api/pipelines").json()}
    assert pub_pipes["pipe-legacy-secret"]["repository"] == "https://github.com/acme/legacy-secret"
    assert pub_pipes["pipe-legacy-secret"]["branch"] == "main"
    assert "dXNlcjpzdXBlcnNlY3JldA==" not in (pub_pipes["pipe-legacy-secret"]["last_scan_error"] or "")
    assert samples["pem_header"] not in (pub_pipes["pipe-legacy-secret"]["last_scan_error"] or "")
    assert pub_pipes["pipe-legacy-normal"]["last_scan_error"] == normal_scan_error

    # 2. Operator API responses redact secrets while preserving normal fields
    op_events = {e["event_id"]: e for e in client.get("/api/events", headers=operator_hdr).json()}
    sec_ev = op_events["EVT-LEGACY-SECRET"]
    for hidden in (
        samples["aws_akia"],
        "synth-bearer-token-9988",
        "legacy_json_api_key_1",
        samples["github_pat_fine"],
        "legacy_db_pw_1",
    ):
        assert hidden not in sec_ev["description"]
        assert hidden not in (sec_ev["code_snippet"] or "")
    assert sec_ev["file_path"] == ".github/workflows/build.yml"
    assert sec_ev["line_number"] == 42
    assert sec_ev["fingerprint"] == "fp-legacy-secret"
    assert sec_ev["commit_sha"] == "deadbeef1234"
    assert op_events["EVT-LEGACY-NORMAL"]["description"] == normal_desc
    assert op_events["EVT-LEGACY-NORMAL"]["code_snippet"] == normal_snippet

    op_logs = {entry["event_id"]: entry for entry in client.get("/api/audit-logs", headers=operator_hdr).json()}
    sec_log = op_logs["EVT-LEGACY-SECRET"]
    for hidden in (samples["stripe_live"], samples["slack_webhook"], "legacy_audit_tok_1", "legacy_audit_sec_2"):
        assert hidden not in sec_log["actor"]
        assert hidden not in (sec_log["reason"] or "")
    assert op_logs["EVT-LEGACY-NORMAL"]["actor"] == "operator"
    assert op_logs["EVT-LEGACY-NORMAL"]["reason"] == normal_reason

    op_pipe = client.get("/api/pipelines/pipe-legacy-secret", headers=operator_hdr).json()
    assert op_pipe["repository"] == "https://github.com/acme/legacy-secret"
    assert op_pipe["branch"] == "main"
    assert op_pipe["last_scan_files"] == 2
    assert op_pipe["last_scan_ref"] == "112233445566"
    assert "dXNlcjpzdXBlcnNlY3JldA==" not in (op_pipe["last_scan_error"] or "")
    assert samples["pem_header"] not in (op_pipe["last_scan_error"] or "")

    # 3. PATCH /api/events/{id}/status and POST /api/pipelines/{id}/scan and POST /api/events also redact
    patch_res = client.patch(
        "/api/events/EVT-LEGACY-SECRET/status",
        headers=operator_hdr,
        json={"status": "INVESTIGATING"},
    )
    assert patch_res.status_code == 200
    patch_body = patch_res.json()
    assert samples["aws_akia"] not in patch_body["description"]
    assert samples["github_pat_fine"] not in (patch_body["code_snippet"] or "")

    scan_active_res = client.post("/api/pipelines/pipe-queued-stale-err/scan", headers=operator_hdr)
    assert scan_active_res.status_code == 202
    assert "dXNlcjpzdXBlcnNlY3JldA==" not in (scan_active_res.json()["last_scan_error"] or "")

    post_ev_res = client.post(
        "/api/events",
        headers=scanner_hdr,
        json={
            "event_id": "EVT-NEW-SECRET-RESP",
            "pipeline_id": "pipe-legacy-normal",
            "source": "scanner",
            "event_type": "SECRET_EXPOSURE",
            "severity": "HIGH",
            "description": f"Detected {samples['slack_bot']} in workflow",
            "code_snippet": f"SLACK={samples['slack_bot']}",
        },
    )
    assert post_ev_res.status_code == 201
    assert samples["slack_bot"] not in post_ev_res.json()["description"]
    assert samples["slack_bot"] not in (post_ev_res.json()["code_snippet"] or "")

    # 4. Stored DB records for older entries remain completely unmodified
    with Session(engine) as db:
        stored_ev = db.query(SecurityEvent).filter_by(event_id="EVT-LEGACY-SECRET").one()
        stored_log = db.query(AuditLog).filter_by(id=legacy_log_id).one()
        stored_pipe = db.query(Pipeline).filter_by(pipeline_id="pipe-legacy-secret").one()
        assert stored_ev.description == raw_desc
        assert stored_ev.code_snippet == raw_snippet
        assert stored_log.actor == raw_actor
        assert stored_log.reason == raw_reason
        assert stored_pipe.last_scan_error == raw_scan_error


def test_structured_logs_and_error_responses_never_leak_secrets(
    api_env,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, _, operator_token, _ = api_env
    samples = _synthetic_samples()
    audit_log = logging.getLogger("pipelineguard.audit")
    orig_handlers = list(audit_log.handlers)
    orig_filters = list(audit_log.filters)
    try:
        audit_log.handlers.clear()
        configure_structured_logging(True)
        audit_log.info("scan error authorization=%s", samples["bearer_val"])
        captured = capsys.readouterr()
        combined = captured.err + captured.out
        assert "synth-bearer-token-9988" not in combined
        assert "[REDACTED]" in combined
    finally:
        audit_log.handlers[:] = orig_handlers
        audit_log.filters[:] = orig_filters

    # Validation errors return generic sanitized JSON
    bad_res = client.post(
        "/api/pipelines",
        headers={"Authorization": f"Bearer {operator_token}", **CSRF},
        json={"pipeline_id": "invalid id!", "name": f"token={samples['aws_akia']}"},
    )
    assert bad_res.status_code == 422
    assert bad_res.json() == {"detail": "Invalid request data"}
    assert samples["aws_akia"] not in bad_res.text
