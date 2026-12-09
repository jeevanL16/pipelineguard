"""Typed models and ResponseAction interface for CI/CD incident response."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ActionKind(str, Enum):
    """Supported incident-response action identifiers."""

    CANCEL_RUN = "cancel_run"
    DISABLE_WORKFLOW = "disable_workflow"
    ROLLBACK_RELEASE = "rollback_release"
    COLLECT_FORENSICS = "collect_forensics"


class ActionOutcome(str, Enum):
    """Lifecycle outcomes recorded for every planned or executed action."""

    PLANNED = "PLANNED"
    DRY_RUN = "DRY_RUN"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"
    SKIPPED_DISABLED = "SKIPPED_DISABLED"
    SKIPPED_COOLDOWN = "SKIPPED_COOLDOWN"
    SKIPPED_RATE_LIMIT = "SKIPPED_RATE_LIMIT"
    SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"
    BLOCKED_ALLOWLIST = "BLOCKED_ALLOWLIST"
    BLOCKED_POLICY = "BLOCKED_POLICY"


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ResponseContext:
    """Normalized incident context passed to response actions."""

    event_id: str
    repository: str
    severity: str
    pipeline_id: str | None = None
    run_id: int | None = None
    workflow_id: str | None = None
    commit_sha: str | None = None
    workflow_path: str | None = None
    previous_release_tag: str | None = None
    target_environment: str | None = None
    local_workflow_file: str | None = None
    local_run_logs: str | None = None
    trigger_metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ActionResult:
    """Outcome record emitted by a ResponseAction or ResponseEngine."""

    action: ActionKind
    provider: str
    outcome: ActionOutcome
    dry_run: bool
    repository: str
    event_id: str
    idempotency_key: str
    message: str
    http_status: int | None = None
    evidence_path: str | None = None
    evidence_sha256: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(default_factory=utc_now_iso)


class ResponseAction(ABC):
    """Abstract interface implemented by all response action providers."""

    kind: ActionKind
    provider_name: str

    @abstractmethod
    def execute(self, context: ResponseContext, *, dry_run: bool = True) -> ActionResult:
        """Execute or dry-run the response action for the given incident context."""
