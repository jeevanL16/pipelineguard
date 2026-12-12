"""Backend integration layer for G1 schema preflight, Phase C RBAC, and Phase E redaction.

All cross-package path setup and imports happen strictly at module load time (never in handlers).
"""

from __future__ import annotations

import ipaddress
import secrets
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import jwt
from fastapi import FastAPI
from sqlalchemy import Engine, inspect
from sqlalchemy.orm import Session
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import app.database as _db_mod  # noqa: E402
from app.auth import ALGORITHM, get_session, is_local_development  # noqa: E402
from app.config import Settings  # noqa: E402
from app.database import Base, SessionLocal, get_db  # noqa: E402

_ORIG_SESSION_LOCAL = SessionLocal
from app.migrations.g1_additive_columns import (  # noqa: E402
    PIPELINE_RUNS_COLUMNS,
    SECURITY_EVENTS_COLUMNS,
)
from app.migrations.g1_additive_columns import upgrade as upgrade_g1_columns  # noqa: E402
from app.migrations.r2_real_scans_and_demo import (  # noqa: E402
    AUDIT_LOGS_R2_COLUMNS,
    PIPELINE_RUNS_R2_COLUMNS,
    PIPELINES_R2_COLUMNS,
    SECURITY_EVENTS_R2_COLUMNS,
)
from app.migrations.r2_real_scans_and_demo import upgrade as upgrade_r2_columns  # noqa: E402
from security.access.config import AccessPolicyConfig, load_access_policy_file  # noqa: E402
from security.access.middleware import AccessControlMiddleware  # noqa: E402
from security.access.models import AccessPrincipal, Role  # noqa: E402
from security.access.rbac import AccessEvaluator  # noqa: E402
from security.secrets.protection.config import LogScannerConfig  # noqa: E402
from security.secrets.protection.log_scanner import LogEnvScanner  # noqa: E402
from security.secrets.protection.redact import redact_secret_text  # noqa: E402

_MAX_STORED_SNIPPET = 512
_CURRENT_HTTP_SCOPE: ContextVar[Scope | None] = ContextVar("_current_http_scope", default=None)


def ensure_g1_schema_preflight(bind_engine: Engine) -> None:
    """Create missing base tables, apply idempotent G1/R2 columns & demo backfill, and verify schema."""
    try:
        Base.metadata.create_all(bind=bind_engine)
        upgrade_g1_columns(bind_engine, dry_run=False)
        inspector = inspect(bind_engine)
        ev_cols = {c["name"] for c in inspector.get_columns("security_events")}
        run_cols = {c["name"] for c in inspector.get_columns("pipeline_runs")}
        missing_ev_g1 = [name for name, _ in SECURITY_EVENTS_COLUMNS if name not in ev_cols]
        missing_run_g1 = [name for name, _ in PIPELINE_RUNS_COLUMNS if name not in run_cols]
        if missing_ev_g1 or missing_run_g1:
            raise RuntimeError(
                f"Missing required G1 columns after migration (security_events={missing_ev_g1}, pipeline_runs={missing_run_g1})"
            )

        upgrade_r2_columns(bind_engine, dry_run=False)
        inspector = inspect(bind_engine)
        ev_cols = {c["name"] for c in inspector.get_columns("security_events")}
        run_cols = {c["name"] for c in inspector.get_columns("pipeline_runs")}
        pipe_cols = {c["name"] for c in inspector.get_columns("pipelines")}
        audit_cols = {c["name"] for c in inspector.get_columns("audit_logs")}
        missing_ev_r2 = [name for name, _ in SECURITY_EVENTS_R2_COLUMNS if name not in ev_cols]
        missing_run_r2 = [name for name, _ in PIPELINE_RUNS_R2_COLUMNS if name not in run_cols]
        missing_pipe = [name for name, _ in PIPELINES_R2_COLUMNS if name not in pipe_cols]
        missing_audit = [name for name, _ in AUDIT_LOGS_R2_COLUMNS if name not in audit_cols]
        if missing_ev_r2 or missing_run_r2 or missing_pipe or missing_audit:
            raise RuntimeError(
                "Missing required R2 columns after migration "
                f"(security_events={missing_ev_r2}, pipeline_runs={missing_run_r2}, "
                f"pipelines={missing_pipe}, audit_logs={missing_audit})"
            )
    except Exception as exc:
        raise RuntimeError(f"Database G1 schema preflight failed: {exc}") from exc


def sanitize_code_snippet(raw: str | None) -> str | None:
    """Redact credentials and cap snippet length before persistence."""
    if raw is None:
        return None
    redacted = redact_secret_text(raw)
    if len(redacted) > _MAX_STORED_SNIPPET:
        return redacted[: _MAX_STORED_SNIPPET - 3] + "..."
    return redacted


def scan_and_redact_ingest_log(log_text: str, description: str) -> tuple[int, str]:
    """Scan submitted log text via Phase E LogEnvScanner and return count + redacted description."""
    scanner = LogEnvScanner(config=LogScannerConfig(enabled=True, preview_mode="none"))
    records = scanner.scan_stream(log_text.splitlines(keepends=True), source_name="<api-ingest>")
    redacted_desc = redact_secret_text(description) or "[REDACTED]"
    return len(records), redacted_desc


def _is_loopback_client(scope: Scope | None) -> bool:
    if scope is None:
        return False
    client = scope.get("client")
    if not client or not client[0]:
        return False
    try:
        return ipaddress.ip_address(str(client[0])).is_loopback
    except ValueError:
        return False


class _ScopeContextWrapper:
    """ASGI wrapper exposing the request scope safely via ContextVar without trusting headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = _CURRENT_HTTP_SCOPE.set(scope)
        try:
            await self.app(scope, receive, send)
        finally:
            _CURRENT_HTTP_SCOPE.reset(token)


def _open_request_db(app: FastAPI) -> tuple[Session, Any | None]:
    override = app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        return next(gen), gen
    if SessionLocal is not _ORIG_SESSION_LOCAL:
        return SessionLocal(), None
    return _db_mod.SessionLocal(), None


def _close_request_db(db: Session, gen: Any | None) -> None:
    if gen is not None:
        try:
            next(gen)
        except StopIteration:
            return
        return
    db.close()


def open_request_db(app: FastAPI) -> tuple[Session, Any | None]:
    """Public helper for background tasks to open a DB session honoring FastAPI dependency overrides."""
    return _open_request_db(app)


def close_request_db(db: Session, gen: Any | None) -> None:
    """Public helper closing a DB session opened via open_request_db()."""
    _close_request_db(db, gen)


def mount_access_control(app: FastAPI, settings: Settings) -> None:
    """Mount Phase C AccessControlMiddleware strictly when settings.access_enabled is True."""
    cfg = (
        load_access_policy_file(settings.access_policy_path)
        if settings.access_policy_path
        else AccessPolicyConfig(enabled=True)
    )
    evaluator = AccessEvaluator(cfg)

    def _extract_backend_principal(headers: Headers) -> AccessPrincipal | None:
        scope = _CURRENT_HTTP_SCOPE.get()
        auth_header = headers.get("authorization", "")

        # 1. Explicit dev role header: ONLY allowed with explicit env flag + non-prod + loopback IP
        explicit_role = headers.get("x-pipelineguard-role", "").strip().lower()
        if (
            explicit_role
            and settings.allow_dev_role_header
            and not settings.production
            and _is_loopback_client(scope)
        ):
            try:
                return AccessPrincipal(
                    actor=headers.get("x-pipelineguard-actor", "local-user"),
                    base_role=Role(explicit_role),
                    auth_source="dev_role_header",
                )
            except ValueError:
                return None

        # 2. Bearer credentials: bound service tokens -> scanner token -> dashboard JWT (with role claim)
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            bound = evaluator.resolve_bearer_token(token)
            if bound is not None:
                return bound
            expected_scanner = settings.scanner_api_token.encode()
            if (
                expected_scanner
                and len(expected_scanner) >= 32
                and secrets.compare_digest(token.encode(), expected_scanner)
            ):
                return AccessPrincipal(
                    actor="scanner",
                    base_role=cfg.legacy_scanner_role,
                    auth_source="backend_scanner_token",
                )
            if len(settings.jwt_secret.encode()) >= 32:
                try:
                    payload = jwt.decode(
                        token,
                        settings.jwt_secret,
                        algorithms=[ALGORITHM],
                        options={"require": ["sub", "exp", "iat", "role"]},
                    )
                except jwt.InvalidTokenError:
                    return None
                if (
                    payload.get("role") == "dashboard"
                    and payload.get("sub") == settings.dashboard_username
                ):
                    return AccessPrincipal(
                        actor=str(payload["sub"]),
                        base_role=cfg.legacy_operator_role,
                        auth_source="backend_jwt",
                    )
            return None

        if "authorization" in headers:
            return None

        # 3. Session cookie and loopback-dev parity with backend/app/auth.py
        if scope is not None:
            request = Request(scope)
            db, gen = _open_request_db(app)
            try:
                if get_session(request, db) is not None:
                    return AccessPrincipal(
                        actor=settings.dashboard_username or "operator",
                        base_role=cfg.legacy_operator_role,
                        auth_source="backend_cookie_session",
                    )
            finally:
                _close_request_db(db, gen)
            if is_local_development(request):
                return AccessPrincipal(
                    actor="admin",
                    base_role=cfg.legacy_operator_role,
                    auth_source="backend_loopback_dev",
                )
        return None

    app.add_middleware(
        AccessControlMiddleware,
        config=cfg,
        evaluator=evaluator,
        principal_extractor=_extract_backend_principal,
    )
    app.add_middleware(_ScopeContextWrapper)
