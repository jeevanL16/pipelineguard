"""Runtime build and active-capability inspection routes."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import require_dashboard_user
from app.config import get_settings
from app.services.notifications import get_notification_config
from app.version import read_app_version, read_commit_sha

router = APIRouter(prefix="/api/settings", tags=["Settings"])


class ActiveCapabilityItem(BaseModel):
    key: str
    label: str
    category: str
    active: bool


class AboutResponse(BaseModel):
    version: str
    commit_sha: str
    environment: str
    database_backend: str
    active_capabilities: list[ActiveCapabilityItem]


@router.get("/about", response_model=AboutResponse)
def get_about(_user: Annotated[dict[str, object], Depends(require_dashboard_user)]) -> AboutResponse:
    """Return runtime build metadata and only genuinely active capabilities."""
    settings = get_settings()
    notif_cfg = get_notification_config()
    token_env = settings.github_proxy_token_env or "GITHUB_TOKEN"
    github_token_active = bool(os.getenv(token_env, "").strip())
    db_backend = "postgresql" if settings.database_url.startswith("postgresql") else "sqlite"

    candidates = [
        ActiveCapabilityItem(
            key="workflow_scanning",
            label="GitHub Actions workflow static scanning (PG-WF-001..023)",
            category="Core",
            active=True,
        ),
        ActiveCapabilityItem(
            key="secrets_detection",
            label="Secret pattern & credential detection with snippet redaction",
            category="Core",
            active=True,
        ),
        ActiveCapabilityItem(
            key="artifact_hash_verification",
            label="SHA-256 artifact integrity verification",
            category="Core",
            active=True,
        ),
        ActiveCapabilityItem(
            key="audit_log",
            label="Append-only security finding audit trail",
            category="Core",
            active=True,
        ),
        ActiveCapabilityItem(
            key="slack_alerts",
            label="Slack webhook notifications",
            category="Integration",
            active=notif_cfg.is_active,
        ),
        ActiveCapabilityItem(
            key="github_token",
            label="Authenticated GitHub repository scanning",
            category="Integration",
            active=github_token_active,
        ),
        ActiveCapabilityItem(
            key="access_control",
            label="Policy-enforced RBAC middleware",
            category="Optional",
            active=settings.access_enabled,
        ),
        ActiveCapabilityItem(
            key="ingest_log_scan",
            label="API log ingestion secret scan & redaction",
            category="Optional",
            active=settings.ingest_scan_enabled,
        ),
        ActiveCapabilityItem(
            key="github_proxy",
            label="Backend SSRF-hardened GitHub metadata proxy",
            category="Optional",
            active=settings.github_proxy_enabled,
        ),
        ActiveCapabilityItem(
            key="prometheus_metrics",
            label="Prometheus /metrics telemetry endpoint",
            category="Optional",
            active=settings.metrics_enabled,
        ),
        ActiveCapabilityItem(
            key="json_logging",
            label="Redacted structured JSON logging",
            category="Optional",
            active=settings.json_logging_enabled,
        ),
        ActiveCapabilityItem(
            key="demo_mode",
            label="Demo fixture visibility (PIPELINEGUARD_DEMO_MODE)",
            category="Optional",
            active=settings.demo_mode,
        ),
    ]

    return AboutResponse(
        version=read_app_version(),
        commit_sha=read_commit_sha(),
        environment="production" if settings.production else "development",
        database_backend=db_backend,
        active_capabilities=[item for item in candidates if item.active],
    )
