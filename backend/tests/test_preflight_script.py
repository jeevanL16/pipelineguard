from __future__ import annotations

import json
import secrets

from scripts.preflight import evaluate_preflight, main


def _valid_prod_env() -> dict[str, str]:
    return {
        "PIPELINEGUARD_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg2://pguser:strongpass@db.internal:5432/pipelineguard",
        "PIPELINEGUARD_ALLOWED_HOSTS": "guard.example.com",
        "PIPELINEGUARD_ALLOWED_ORIGINS": "https://guard.example.com",
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_OPERATOR_API_TOKEN": secrets.token_urlsafe(32),
        "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_DEMO_MODE": "false",
        "GITHUB_TOKEN": "github_pat_synthetic_placeholder_for_test",
    }


def test_preflight_passes_valid_production_env(tmp_path, capsys):
    env_file = tmp_path / ".env.prod"
    env = _valid_prod_env()
    env_file.write_text("\n".join(f"{k}={v}" for k, v in env.items()), encoding="utf-8")

    code = main(["--env-file", str(env_file), "--json"])
    assert code == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["ok"] is True
    # Secrets must never be echoed in preflight output
    assert env["PIPELINEGUARD_JWT_SECRET"] not in captured.out
    assert env["PIPELINEGUARD_OPERATOR_API_TOKEN"] not in captured.out
    assert env["PIPELINEGUARD_SCANNER_API_TOKEN"] not in captured.out
    assert env["GITHUB_TOKEN"] not in captured.out


def test_preflight_accepts_normalized_managed_postgres_and_neon_ssl():
    env = _valid_prod_env()
    env["DATABASE_URL"] = (
        "postgres://neon-user:example@ep-example.neon.tech/pipelineguard"
        "?sslmode=require&channel_binding=require"
    )
    checks = evaluate_preflight(env, allow_sqlite=False, check_db=False)
    assert not any(check.status == "FAIL" for check in checks)


def test_preflight_fails_on_insecure_production_invariants():
    base = _valid_prod_env()
    bad_cases = [
        {"DATABASE_URL": "sqlite:///./pipelineguard.db"},
        {"PIPELINEGUARD_LOOPBACK_ACCESS": "true"},
        {"PIPELINEGUARD_DEMO_MODE": "true"},
        {"PIPELINEGUARD_OPERATOR_API_TOKEN": "too-short"},
        {"PIPELINEGUARD_JWT_SECRET": "too-short"},
        {"PIPELINEGUARD_SCANNER_API_TOKEN": base["PIPELINEGUARD_JWT_SECRET"]},
        {"PIPELINEGUARD_ALLOWED_ORIGINS": "http://guard.example.com"},
        {"PIPELINEGUARD_ALLOWED_HOSTS": "*"},
    ]
    for patch in bad_cases:
        cur = dict(base)
        cur.update(patch)
        checks = evaluate_preflight(cur, allow_sqlite=False, check_db=False)
        assert any(c.status == "FAIL" for c in checks), f"Expected failure for {patch}"
