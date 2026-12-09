"""Policy-driven incident response orchestration engine with safety gates."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import httpx

from security.response.config import VALID_SEVERITIES, ResponsePolicyConfig
from security.response.forensics import ForensicCollector
from security.response.models import (
    ActionKind,
    ActionOutcome,
    ActionResult,
    ResponseAction,
    ResponseContext,
)
from security.response.providers import (
    GitHubActionsProvider,
    GitHubApiSettings,
    compute_idempotency_key,
)

AuditSink = Callable[[ActionResult, ResponseContext], object]


class ResponseEngine:
    """Coordinates policy lookup, safety gates, idempotency, cooldowns, and rate limits."""

    def __init__(
        self,
        config: ResponsePolicyConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] | None = None,
        audit_sink: AuditSink | None = None,
        idempotency_checker: Callable[[str], bool] | None = None,
    ) -> None:
        self._config = config
        self._transport = transport
        self._clock = clock or time.monotonic
        self._audit_sink = audit_sink
        self._idempotency_checker = idempotency_checker
        self._lock = threading.Lock()
        self._completed_keys: set[str] = set()
        self._cooldowns: dict[tuple[str, ActionKind], float] = {}
        self._window_timestamps: deque[float] = deque()

    def _emit_audit(self, result: ActionResult, context: ResponseContext) -> None:
        if self._audit_sink is not None:
            self._audit_sink(result, context)

    def _build_action(self, kind: ActionKind) -> ResponseAction:
        provider = GitHubActionsProvider(
            GitHubApiSettings(
                api_base_url=self._config.github_api_base_url,
                token=self._config.read_api_token(),
                timeout_seconds=self._config.http_timeout_seconds,
                allow_insecure_http=self._config.allow_insecure_http,
                transport=self._transport,
            )
        )
        if kind == ActionKind.CANCEL_RUN:
            return provider.cancel_run_action()
        if kind == ActionKind.DISABLE_WORKFLOW:
            return provider.disable_workflow_action()
        if kind == ActionKind.ROLLBACK_RELEASE:
            return provider.rollback_action(mode=self._config.rollback_mode)
        evidence_root = Path(self._config.evidence_dir) if self._config.evidence_dir else Path()
        return ForensicCollector(evidence_root, github_provider=provider)

    def _reserve_slot(
        self,
        *,
        repository: str,
        kind: ActionKind,
        idempotency_key: str,
        now: float,
    ) -> ActionOutcome | None:
        repo_key = repository.lower()
        if self._idempotency_checker is not None and self._idempotency_checker(idempotency_key):
            return ActionOutcome.SKIPPED_DUPLICATE
        with self._lock:
            if idempotency_key in self._completed_keys:
                return ActionOutcome.SKIPPED_DUPLICATE
            last_run = self._cooldowns.get((repo_key, kind))
            if (
                last_run is not None
                and self._config.cooldown_seconds > 0
                and (now - last_run) < self._config.cooldown_seconds
            ):
                return ActionOutcome.SKIPPED_COOLDOWN
            if self._config.rate_limit_max_actions > 0 and self._config.rate_limit_window_seconds > 0:
                cutoff = now - self._config.rate_limit_window_seconds
                while self._window_timestamps and self._window_timestamps[0] <= cutoff:
                    self._window_timestamps.popleft()
                if len(self._window_timestamps) >= self._config.rate_limit_max_actions:
                    return ActionOutcome.SKIPPED_RATE_LIMIT
            return None

    def _commit_slot(
        self,
        *,
        repository: str,
        kind: ActionKind,
        idempotency_key: str,
        now: float,
    ) -> None:
        repo_key = repository.lower()
        with self._lock:
            self._completed_keys.add(idempotency_key)
            self._cooldowns[(repo_key, kind)] = now
            self._window_timestamps.append(now)

    def handle_event(
        self,
        context: ResponseContext,
        *,
        dry_run_override: bool | None = None,
    ) -> list[ActionResult]:
        """Evaluate policy for a finding context and execute/dry-run permitted actions."""
        sev = context.severity.strip().upper()
        if sev not in VALID_SEVERITIES:
            blocked = ActionResult(
                action=ActionKind.COLLECT_FORENSICS,
                provider="policy-engine",
                outcome=ActionOutcome.BLOCKED_POLICY,
                dry_run=True,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=compute_idempotency_key(context, ActionKind.COLLECT_FORENSICS),
                message=f"Unsupported finding severity {context.severity!r}; failing closed",
            )
            self._emit_audit(blocked, context)
            return [blocked]

        planned = self._config.severity_actions.get(sev, ())
        if not planned:
            return []

        effective_dry_run = self._config.dry_run if dry_run_override is None else (self._config.dry_run or dry_run_override)

        if not self._config.enabled:
            results: list[ActionResult] = []
            for kind in planned:
                res = ActionResult(
                    action=kind,
                    provider="policy-engine",
                    outcome=ActionOutcome.SKIPPED_DISABLED,
                    dry_run=True,
                    repository=context.repository,
                    event_id=context.event_id,
                    idempotency_key=compute_idempotency_key(context, kind),
                    message="Response engine feature flag is disabled (enabled=false)",
                )
                self._emit_audit(res, context)
                results.append(res)
            return results

        if not self._config.is_repo_allowed(context.repository):
            blocked_results: list[ActionResult] = []
            for kind in planned:
                res = ActionResult(
                    action=kind,
                    provider="policy-engine",
                    outcome=ActionOutcome.BLOCKED_ALLOWLIST,
                    dry_run=effective_dry_run,
                    repository=context.repository,
                    event_id=context.event_id,
                    idempotency_key=compute_idempotency_key(context, kind),
                    message=f"Repository {context.repository!r} is not in allowed_repositories",
                )
                self._emit_audit(res, context)
                blocked_results.append(res)
            return blocked_results

        results = []
        for kind in planned:
            key = compute_idempotency_key(context, kind)
            now = self._clock()
            gate_outcome = self._reserve_slot(
                repository=context.repository,
                kind=kind,
                idempotency_key=key,
                now=now,
            )
            if gate_outcome is not None:
                skipped = ActionResult(
                    action=kind,
                    provider="policy-engine",
                    outcome=gate_outcome,
                    dry_run=effective_dry_run,
                    repository=context.repository,
                    event_id=context.event_id,
                    idempotency_key=key,
                    message=f"Action {kind.value} skipped due to {gate_outcome.value}",
                )
                self._emit_audit(skipped, context)
                results.append(skipped)
                continue

            if not effective_dry_run and (not self._config.github_api_base_url or not self._config.read_api_token()):
                blocked_live = ActionResult(
                    action=kind,
                    provider="policy-engine",
                    outcome=ActionOutcome.BLOCKED_POLICY,
                    dry_run=False,
                    repository=context.repository,
                    event_id=context.event_id,
                    idempotency_key=key,
                    message="Live execution requires both github_api_base_url and configured API token in env",
                )
                self._emit_audit(blocked_live, context)
                results.append(blocked_live)
                continue

            planned_res = ActionResult(
                action=kind,
                provider="policy-engine",
                outcome=ActionOutcome.PLANNED,
                dry_run=effective_dry_run,
                repository=context.repository,
                event_id=context.event_id,
                idempotency_key=key,
                message=f"Planned response action {kind.value} (dry_run={effective_dry_run})",
            )
            self._emit_audit(planned_res, context)

            action = self._build_action(kind)
            outcome_res = action.execute(context, dry_run=effective_dry_run)
            if outcome_res.outcome in {ActionOutcome.EXECUTED, ActionOutcome.DRY_RUN}:
                self._commit_slot(
                    repository=context.repository,
                    kind=kind,
                    idempotency_key=key,
                    now=now,
                )
            self._emit_audit(outcome_res, context)
            results.append(outcome_res)
        return results
