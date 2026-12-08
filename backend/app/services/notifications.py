"""Env-driven, fail-safe Slack webhook notification service for committed SecurityEvents."""

from __future__ import annotations

import argparse
import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.config import get_settings

logger = logging.getLogger("pipelineguard.notifications")

_SEVERITY_RANK: dict[str, int] = {
    "ALL": 0,
    "INFO": 10,
    "LOW": 20,
    "MEDIUM": 30,
    "HIGH": 40,
    "CRITICAL": 50,
}

# Redact accidental token-like strings or control chars before forwarding event excerpts to Slack
_SECRET_TOKEN_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|sk_live_[A-Za-z0-9]{12,}|Bearer\s+[A-Za-z0-9._\-+/=]{8,})",
    re.IGNORECASE,
)
_CTRL_OR_BIDI_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")

_HOOKS_LOCK = threading.Lock()
_HOOKS_REGISTERED = False


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_timeout(value: str | None, default: float = 3.0) -> float:
    if value is None or not value.strip():
        return default
    try:
        parsed = float(value.strip())
    except ValueError:
        return default
    return max(0.5, min(parsed, 15.0))


def sanitize_notification_text(value: str | None, max_len: int = 240) -> str:
    """Strip control/bidi characters, redact secret-like tokens, and neutralize Slack mass-mentions."""
    if not value:
        return ""
    cleaned = _CTRL_OR_BIDI_RE.sub("", str(value)).strip()
    cleaned = _SECRET_TOKEN_RE.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass(frozen=True)
class NotificationConfig:
    webhook_url: str
    enabled: bool
    min_severity: str
    alert_on_new_event: bool
    alert_on_status_change: bool
    timeout_seconds: float
    project_name: str
    allow_insecure_http: bool

    @property
    def is_valid_webhook(self) -> bool:
        if not self.webhook_url or any(char.isspace() for char in self.webhook_url) or "\\" in self.webhook_url:
            return False
        try:
            parsed = urlsplit(self.webhook_url)
            port = parsed.port
        except ValueError:
            return False
        if parsed.username is not None or parsed.query or parsed.fragment:
            return False
        if parsed.scheme == "https":
            return (
                parsed.hostname in {"hooks.slack.com", "hooks.slack-gov.com"}
                and port in {None, 443}
                and re.fullmatch(r"/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+", parsed.path) is not None
            )
        return (
            self.allow_insecure_http and not get_settings().production and parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "::1"}
        )

    @property
    def is_active(self) -> bool:
        return self.enabled and self.is_valid_webhook

    def matches_severity(self, severity: str | None) -> bool:
        event_rank = _SEVERITY_RANK.get((severity or "").strip().upper(), _SEVERITY_RANK["MEDIUM"])
        threshold_rank = _SEVERITY_RANK.get(self.min_severity, _SEVERITY_RANK["HIGH"])
        return event_rank >= threshold_rank


def get_notification_config() -> NotificationConfig:
    """Read Slack notification settings dynamically from environment variables."""
    webhook = (
        os.getenv("PIPELINEGUARD_SLACK_WEBHOOK_URL", "").strip()
        or os.getenv("PIPELINEGUARD_ALERT_WEBHOOK_URL", "").strip()
    )
    raw_min = os.getenv("PIPELINEGUARD_ALERT_MIN_SEVERITY", "HIGH").strip().upper()
    min_sev = raw_min if raw_min in _SEVERITY_RANK else "HIGH"
    return NotificationConfig(
        webhook_url=webhook,
        enabled=_parse_bool(os.getenv("PIPELINEGUARD_ALERT_ENABLED"), default=True),
        min_severity=min_sev,
        alert_on_new_event=_parse_bool(os.getenv("PIPELINEGUARD_ALERT_ON_NEW_EVENT"), default=True),
        alert_on_status_change=_parse_bool(os.getenv("PIPELINEGUARD_ALERT_ON_STATUS_CHANGE"), default=False),
        timeout_seconds=_parse_timeout(os.getenv("PIPELINEGUARD_ALERT_TIMEOUT_SECONDS"), default=3.0),
        project_name=sanitize_notification_text(
            os.getenv("PIPELINEGUARD_ALERT_PROJECT_NAME", "PipelineGuard") or "PipelineGuard",
            max_len=60,
        ),
        allow_insecure_http=_parse_bool(os.getenv("PIPELINEGUARD_ALERT_ALLOW_INSECURE_HTTP"), default=False),
    )


def build_event_slack_payload(event_snapshot: dict[str, Any], cfg: NotificationConfig) -> dict[str, Any]:
    """Format a dynamic Slack webhook payload directly from a committed SecurityEvent snapshot."""
    sev = sanitize_notification_text(str(event_snapshot.get("severity", "UNKNOWN")).upper(), 20)
    event_id = sanitize_notification_text(str(event_snapshot.get("event_id", "unknown")), 80)
    pipeline_id = sanitize_notification_text(str(event_snapshot.get("pipeline_id") or "unassigned"), 80)
    source = sanitize_notification_text(str(event_snapshot.get("source", "unknown")), 80)
    event_type = sanitize_notification_text(str(event_snapshot.get("event_type", "security_event")), 80)
    status = sanitize_notification_text(str(event_snapshot.get("status", "OPEN")), 40)
    risk_score = int(event_snapshot.get("risk_score", 0) or 0)
    summary = sanitize_notification_text(str(event_snapshot.get("description", "")), 220)

    headline = f"[{cfg.project_name}] {sev} Security Event: {event_id} (Risk {risk_score}/100)"
    details = (
        f"• *Pipeline:* `{pipeline_id}`  |  *Source:* `{source}`\n"
        f"• *Type:* `{event_type}`  |  *Status:* `{status}`\n"
        f"• *Summary:* {summary}"
    )
    return {
        "text": f"{headline}\n{details}",
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": headline[:150], "emoji": False},
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": details},
            },
        ],
    }


def build_status_slack_payload(audit_snapshot: dict[str, Any], cfg: NotificationConfig) -> dict[str, Any]:
    """Format a dynamic Slack webhook payload from a committed AuditLog transition snapshot."""
    event_id = sanitize_notification_text(str(audit_snapshot.get("event_id", "unknown")), 80)
    prev_st = sanitize_notification_text(str(audit_snapshot.get("previous_status", "")), 40)
    new_st = sanitize_notification_text(str(audit_snapshot.get("new_status", "")), 40)
    text = f"[{cfg.project_name}] Finding `{event_id}` status updated: `{prev_st}` -> `{new_st}`"
    return {"text": text}


def send_slack_payload(payload: dict[str, Any], cfg: NotificationConfig) -> bool:
    """Deliver payload via Slack-compatible webhook without raising into the caller."""
    if not cfg.is_active:
        return False
    try:
        with httpx.Client(timeout=cfg.timeout_seconds, follow_redirects=False, trust_env=False) as client:
            resp = client.post(cfg.webhook_url, json=payload)
        if 200 <= resp.status_code < 300:
            return True
        logger.warning("Slack webhook returned non-2xx status: %s", resp.status_code)
        return False
    except Exception as exc:
        logger.warning("Slack webhook delivery failed: %s", type(exc).__name__)
        return False


def _dispatch_async(payloads: list[dict[str, Any]], cfg: NotificationConfig) -> None:
    if not payloads or not cfg.is_active:
        return

    def _worker() -> None:
        for item in payloads:
            send_slack_payload(item, cfg)

    threading.Thread(target=_worker, name="pg-slack-notify", daemon=True).start()


def _on_after_flush(session: Session, _flush_context: Any) -> None:
    cfg = get_notification_config()
    if not cfg.is_active:
        return

    pending: list[dict[str, Any]] = session.info.setdefault("_pg_pending_alerts", [])
    for obj in session.new:
        tbl = getattr(obj, "__tablename__", None)
        if tbl == "security_events" and cfg.alert_on_new_event:
            severity = getattr(obj, "severity", None)
            if cfg.matches_severity(severity):
                pending.append(
                    build_event_slack_payload(
                        {
                            "event_id": getattr(obj, "event_id", ""),
                            "pipeline_id": getattr(obj, "pipeline_id", None),
                            "source": getattr(obj, "source", ""),
                            "event_type": getattr(obj, "event_type", ""),
                            "severity": severity,
                            "risk_score": getattr(obj, "risk_score", 0),
                            "status": getattr(obj, "status", "OPEN"),
                            "description": getattr(obj, "description", ""),
                        },
                        cfg,
                    )
                )
        elif tbl == "audit_logs" and cfg.alert_on_status_change:
            pending.append(
                build_status_slack_payload(
                    {
                        "event_id": getattr(obj, "event_id", ""),
                        "previous_status": getattr(obj, "previous_status", ""),
                        "new_status": getattr(obj, "new_status", ""),
                        "actor": getattr(obj, "actor", "system"),
                    },
                    cfg,
                )
            )


def _on_after_commit(session: Session) -> None:
    payloads = session.info.pop("_pg_pending_alerts", [])
    if payloads:
        _dispatch_async(payloads, get_notification_config())


def _on_after_rollback(session: Session) -> None:
    session.info.pop("_pg_pending_alerts", None)


def register_notification_hooks() -> bool:
    """Idempotently attach post-commit Slack notification hooks without altering existing routes."""
    global _HOOKS_REGISTERED
    with _HOOKS_LOCK:
        if _HOOKS_REGISTERED:
            return False
        event.listen(Session, "after_flush", _on_after_flush)
        event.listen(Session, "after_commit", _on_after_commit)
        event.listen(Session, "after_rollback", _on_after_rollback)
        _HOOKS_REGISTERED = True
        return True


def _main() -> int:
    parser = argparse.ArgumentParser(description="PipelineGuard Slack notification helper")
    parser.add_argument("--check", action="store_true", help="Inspect notification env configuration safely")
    parser.add_argument("--send-test", action="store_true", help="Send one live Slack test notification using env config")
    args = parser.parse_args()

    cfg = get_notification_config()
    if args.check or not args.send_test:
        print(
            f"enabled={cfg.enabled} valid_webhook={cfg.is_valid_webhook} active={cfg.is_active} "
            f"min_severity={cfg.min_severity} on_new_event={cfg.alert_on_new_event} "
            f"on_status_change={cfg.alert_on_status_change} timeout={cfg.timeout_seconds}s"
        )
        if not args.send_test:
            return 0

    if not cfg.is_active:
        print("Notification skipped: webhook not configured or invalid.")
        return 1

    ok = send_slack_payload(
        {"text": f"[{cfg.project_name}] Slack webhook connectivity check succeeded."},
        cfg,
    )
    print("Slack test notification sent." if ok else "Slack test notification failed.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_main())
