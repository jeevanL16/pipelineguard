"""Tests verifying fail-closed production startup config and optional flags OFF by default."""

from __future__ import annotations

import secrets

import pytest
from app.auth import hash_password
from app.config import Settings, get_settings


def _valid_prod_env() -> dict[str, str]:
    return {
        "PIPELINEGUARD_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg2://pguser:strongpass@db.internal:5432/pipelineguard",
        "PIPELINEGUARD_ALLOWED_HOSTS": "console.example.com",
        "PIPELINEGUARD_ALLOWED_ORIGINS": "https://console.example.com",
        "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
        "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(secrets.token_urlsafe(24)),
        "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
        "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
        "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
        "PIPELINEGUARD_DEMO_MODE": "false",
        "PIPELINEGUARD_COOKIE_SECURE": "true",
    }


def _apply_env(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> None:
    get_settings.cache_clear()
    for key in list(env):
        monkeypatch.setenv(key, env[key])


@pytest.mark.parametrize(
    ("mutator", "expected_msg"),
    [
        (lambda e: e.update({"PIPELINEGUARD_JWT_SECRET": "short"}), "independent JWT and scanner"),
        (
            lambda e: e.update({"PIPELINEGUARD_JWT_SECRET": "pipelineguard_secret_" + "x" * 20}),
            "independent JWT and scanner",
        ),
        (lambda e: e.update({"PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": ""}), "independent JWT and scanner"),
        (lambda e: e.update({"PIPELINEGUARD_SCANNER_API_TOKEN": ""}), "independent JWT and scanner"),
        (
            lambda e: e.update({"PIPELINEGUARD_SCANNER_API_TOKEN": "pipelineguard_scanner_" + "y" * 20}),
            "independent JWT and scanner",
        ),
        (lambda e: e.update({"PIPELINEGUARD_LOOPBACK_ACCESS": "true"}), "PIPELINEGUARD_LOOPBACK_ACCESS must be false"),
        (lambda e: e.update({"PIPELINEGUARD_DEMO_MODE": "true"}), "PIPELINEGUARD_DEMO_MODE must be false"),
        (lambda e: e.update({"PIPELINEGUARD_ALLOWED_ORIGINS": ""}), "PIPELINEGUARD_ALLOWED_ORIGINS must list explicit HTTPS"),
        (lambda e: e.update({"PIPELINEGUARD_ALLOWED_ORIGINS": "*"}), "PIPELINEGUARD_ALLOWED_ORIGINS must list exact origins"),
        (lambda e: e.update({"PIPELINEGUARD_ALLOWED_ORIGINS": "https://*.example.com"}), "PIPELINEGUARD_ALLOWED_ORIGINS must list exact origins"),
        (lambda e: e.update({"PIPELINEGUARD_ALLOWED_ORIGINS": "http://console.example.com"}), "PIPELINEGUARD_ALLOWED_ORIGINS must list exact origins"),
        (lambda e: e.update({"PIPELINEGUARD_COOKIE_SECURE": "false"}), "PIPELINEGUARD_COOKIE_SECURE must be true"),
        (lambda e: e.update({"DATABASE_URL": ""}), "DATABASE_URL is required"),
    ],
)
def test_production_startup_refuses_unsafe_config(
    monkeypatch: pytest.MonkeyPatch, mutator, expected_msg: str
) -> None:
    env = _valid_prod_env()
    mutator(env)
    _apply_env(monkeypatch, env)
    try:
        with pytest.raises(RuntimeError, match=expected_msg):
            get_settings()
    finally:
        get_settings.cache_clear()


def test_production_defaults_keep_optional_security_flags_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = _valid_prod_env()
    for opt in (
        "PIPELINEGUARD_ACCESS_ENABLED",
        "PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER",
        "PIPELINEGUARD_INGEST_SCAN_ENABLED",
        "PIPELINEGUARD_GITHUB_PROXY_ENABLED",
        "PIPELINEGUARD_METRICS_ENABLED",
        "PIPELINEGUARD_JSON_LOGGING",
        "PIPELINEGUARD_RESPONSE_ENABLED",
        "PIPELINEGUARD_JIT_ENABLED",
        "PIPELINEGUARD_MFA_ENABLED",
    ):
        monkeypatch.delenv(opt, raising=False)
    _apply_env(monkeypatch, env)
    try:
        cfg: Settings = get_settings()
        assert cfg.production is True
        assert cfg.cookie_secure is True
        assert cfg.loopback_access is False
        assert cfg.demo_mode is False
        assert cfg.access_enabled is False
        assert cfg.allow_dev_role_header is False
        assert cfg.ingest_scan_enabled is False
        assert cfg.github_proxy_enabled is False
        assert cfg.metrics_enabled is False
        assert cfg.json_logging_enabled is False
    finally:
        get_settings.cache_clear()


def test_psycopg_url_is_normalized_to_psycopg2(monkeypatch: pytest.MonkeyPatch) -> None:
    env = _valid_prod_env()
    env["DATABASE_URL"] = (
        "postgresql+psycopg://neon-user:example@ep-example.neon.tech/pipelineguard"
        "?sslmode=require"
    )
    _apply_env(monkeypatch, env)
    try:
        database_url = get_settings().database_url
        assert database_url.startswith("postgresql+psycopg2://")
        assert "+psycopg://" not in database_url
        assert "sslmode=require" in database_url
    finally:
        get_settings.cache_clear()


def test_managed_postgres_url_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    env = _valid_prod_env()
    env["DATABASE_URL"] = (
        "postgresql://neon-user:example@ep-example.neon.tech/pipelineguard"
        "?sslmode=require"
    )
    _apply_env(monkeypatch, env)
    try:
        assert get_settings().database_url.startswith("postgresql+psycopg2://")
        assert "sslmode=require" in get_settings().database_url
    finally:
        get_settings.cache_clear()
