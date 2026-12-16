"""Deployment preflight checks for PipelineGuard production and staging environments.

Validates all invariants enforced by backend/app/config.py without printing secrets.
Usage:
    python scripts/preflight.py
    python scripts/preflight.py --env-file deploy/docker/.env --check-db --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import create_engine, inspect, text

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Literal["PASS", "WARN", "FAIL"]
    detail: str


def normalize_database_url(database_url: str) -> str:
    database_url = database_url.strip()
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg2://" + database_url[len("postgres://") :]
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + database_url[len("postgresql://") :]
    if database_url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg2://" + database_url[len("postgresql+psycopg://") :]
    return database_url


def _parse_bool(val: str | None, *, default: bool) -> bool:
    if val is None or not val.strip():
        return default
    return val.strip().lower() == "true"


def evaluate_preflight(
    env: dict[str, str],
    *,
    allow_sqlite: bool = False,
    check_db: bool = False,
) -> list[CheckResult]:
    results: list[CheckResult] = []
    mode = env.get("PIPELINEGUARD_ENV", "development").strip()
    is_prod = mode == "production"

    if mode not in {"development", "production"}:
        results.append(CheckResult("environment", "FAIL", "PIPELINEGUARD_ENV must be 'development' or 'production'"))
    elif is_prod:
        results.append(CheckResult("environment", "PASS", "PIPELINEGUARD_ENV=production"))
    else:
        results.append(CheckResult("environment", "WARN", f"PIPELINEGUARD_ENV={mode} (not production)"))

    db_url = normalize_database_url(env.get("DATABASE_URL", ""))
    if not db_url:
        results.append(CheckResult("database_url", "FAIL", "DATABASE_URL is empty"))
    elif db_url.startswith("sqlite") and not allow_sqlite:
        results.append(CheckResult("database_url", "FAIL", "SQLite URL configured; production requires PostgreSQL"))
    elif is_prod and not db_url.startswith("postgresql+"):
        results.append(CheckResult("database_url", "FAIL", "DATABASE_URL must use PostgreSQL in production"))
    else:
        dialect = "sqlite" if db_url.startswith("sqlite") else db_url.split("://", 1)[0].split("+", 1)[0]
        results.append(CheckResult("database_url", "PASS", f"Configured ({dialect})"))

    hosts = [h.strip() for h in env.get("PIPELINEGUARD_ALLOWED_HOSTS", "").split(",") if h.strip()]
    if is_prod and (not hosts or any("*" in h for h in hosts)):
        results.append(CheckResult("allowed_hosts", "FAIL", "PIPELINEGUARD_ALLOWED_HOSTS must list explicit hostnames without '*'"))
    elif hosts:
        results.append(CheckResult("allowed_hosts", "PASS", f"{len(hosts)} trusted hostname(s)"))
    else:
        results.append(CheckResult("allowed_hosts", "WARN", "Using development localhost defaults"))

    origins = [o.strip() for o in env.get("PIPELINEGUARD_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    bad_origins = []
    for origin in origins:
        parsed = urlsplit(origin)
        schemes = {"https"} if is_prod else {"http", "https"}
        if (
            parsed.scheme not in schemes
            or not parsed.hostname
            or parsed.username is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or "*" in parsed.netloc
        ):
            bad_origins.append(origin)
    if is_prod and (not origins or bad_origins):
        results.append(CheckResult("allowed_origins", "FAIL", "PIPELINEGUARD_ALLOWED_ORIGINS must contain exact HTTPS origins"))
    elif bad_origins:
        results.append(CheckResult("allowed_origins", "FAIL", "Malformed origin in PIPELINEGUARD_ALLOWED_ORIGINS"))
    else:
        results.append(CheckResult("allowed_origins", "PASS", f"{len(origins)} origin(s) validated"))

    weak = {"changeme", "default", "secret", "password", "pipelineguard"}
    jwt_secret = env.get("PIPELINEGUARD_JWT_SECRET", "")
    operator_token = env.get("PIPELINEGUARD_OPERATOR_API_TOKEN", "")
    scanner_token = env.get("PIPELINEGUARD_SCANNER_API_TOKEN", "")
    operator_ok = (
        len(operator_token.encode()) >= 32
        and operator_token.strip().lower() not in weak
        and not operator_token.startswith("pipelineguard_operator_")
    )
    scanner_ok = (
        len(scanner_token.encode()) >= 32
        and scanner_token.strip().lower() not in weak
        and not scanner_token.startswith("pipelineguard_scanner_")
    )
    if not operator_ok:
        results.append(CheckResult("operator_api_token", "FAIL" if is_prod else "WARN", "Operator API token missing, <32 bytes, or uses a weak value"))
    else:
        results.append(CheckResult("operator_api_token", "PASS", f"Configured ({len(operator_token.encode())} bytes)"))

    if not scanner_ok or (operator_ok and scanner_ok and operator_token == scanner_token):
        results.append(CheckResult("scanner_token", "FAIL" if is_prod else "WARN", "Scanner token missing, <32 bytes, weak, or equal to operator token"))
    else:
        results.append(CheckResult("scanner_token", "PASS", f"Configured ({len(scanner_token.encode())} bytes)"))

    jwt_ok = not jwt_secret or (
        len(jwt_secret.encode()) >= 32
        and jwt_secret.strip().lower() not in weak
        and not jwt_secret.startswith("pipelineguard_secret_")
        and jwt_secret not in {operator_token, scanner_token}
    )
    if not jwt_ok:
        results.append(CheckResult("jwt_secret", "FAIL", "Optional JWT secret is invalid or reused"))
    elif jwt_secret:
        results.append(CheckResult("jwt_secret", "PASS", f"Configured ({len(jwt_secret.encode())} bytes)"))

    loopback = _parse_bool(env.get("PIPELINEGUARD_LOOPBACK_ACCESS"), default=False)
    demo_mode = _parse_bool(env.get("PIPELINEGUARD_DEMO_MODE"), default=False)
    if is_prod and loopback:
        results.append(CheckResult("loopback_access", "FAIL", "PIPELINEGUARD_LOOPBACK_ACCESS must be false in production"))
    else:
        results.append(CheckResult("loopback_access", "PASS", f"loopback_access={str(loopback).lower()}"))

    if is_prod and demo_mode:
        results.append(CheckResult("demo_mode", "FAIL", "PIPELINEGUARD_DEMO_MODE must be false in production"))
    elif demo_mode:
        results.append(CheckResult("demo_mode", "WARN", "demo_mode=true (fixtures visible)"))
    else:
        results.append(CheckResult("demo_mode", "PASS", "demo_mode=false"))

    if _parse_bool(env.get("PIPELINEGUARD_METRICS_ENABLED"), default=False) and len(env.get("PIPELINEGUARD_METRICS_TOKEN", "").encode()) < 16:
        results.append(CheckResult("metrics_token", "FAIL", "PIPELINEGUARD_METRICS_ENABLED=true requires a >=16-byte PIPELINEGUARD_METRICS_TOKEN"))

    token_env = env.get("PIPELINEGUARD_GITHUB_PROXY_TOKEN_ENV", "GITHUB_TOKEN").strip() or "GITHUB_TOKEN"
    if env.get(token_env, "").strip():
        results.append(CheckResult("github_token", "PASS", f"{token_env} configured (5,000 req/hr limit)"))
    else:
        results.append(CheckResult("github_token", "WARN", f"{token_env} not set; unauthenticated 60 req/hr GitHub limit applies"))

    if check_db and db_url:
        try:
            eng = create_engine(db_url, pool_pre_ping=True)
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            insp = inspect(eng)
            tables = set(insp.get_table_names())
            needed = {"pipelines", "pipeline_runs", "security_events", "audit_logs"}
            missing = sorted(needed - tables)
            if missing:
                results.append(CheckResult("database_schema", "FAIL", f"Missing tables: {missing}. Run python -m backend.app.migrate upgrade"))
            else:
                ev_cols = {c["name"] for c in insp.get_columns("security_events")}
                if {"is_demo", "file_path", "line_number", "code_snippet"} <= ev_cols:
                    results.append(CheckResult("database_schema", "PASS", "Connected and G1/R2 schema columns verified"))
                else:
                    results.append(CheckResult("database_schema", "FAIL", "Schema missing G1/R2 columns; run python -m backend.app.migrate upgrade"))
            eng.dispose()
        except Exception as exc:
            results.append(CheckResult("database_schema", "FAIL", f"Database check failed: {type(exc).__name__}"))

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate PipelineGuard deployment environment and schema readiness.")
    parser.add_argument("--env-file", help="Optional .env file to load before inspecting variables")
    parser.add_argument("--allow-sqlite", action="store_true", help="Allow SQLite DATABASE_URL (for single-host/staging)")
    parser.add_argument("--check-db", action="store_true", help="Connect to DATABASE_URL and verify required tables/columns")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    if args.env_file:
        env_path = Path(args.env_file)
        if not env_path.is_file():
            print(f"Env file not found: {env_path}", file=sys.stderr)
            return 2
        from dotenv import dotenv_values
        for k, v in dotenv_values(env_path).items():
            if v is not None:
                env[k] = v

    results = evaluate_preflight(env, allow_sqlite=args.allow_sqlite, check_db=args.check_db)
    failures = [r for r in results if r.status == "FAIL"]

    if args.json:
        print(json.dumps({"ok": len(failures) == 0, "checks": [asdict(r) for r in results]}, indent=2))
    else:
        for r in results:
            print(f"[{r.status:4s}] {r.name:<24s} {r.detail}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
