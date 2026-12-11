"""Runtime CI telemetry ingestion, HMAC webhook validation, log redaction, and anomaly detection."""

from __future__ import annotations

import fnmatch
import hashlib
import hmac
import os
import re
import time
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlparse

import httpx

from security.ci.config import CiFeatureDisabledError, TelemetryConfig
from security.secrets.protection.config import LogScannerConfig
from security.secrets.protection.log_scanner import LogEnvScanner
from security.secrets.protection.redact import redact_secret_text
from security.workflow.finding import CONFIDENCE_HIGH, CONFIDENCE_MEDIUM, Finding

_URL_IN_LOG_RE: Final[re.Pattern[str]] = re.compile(
    r"https?://([A-Za-z0-9.-]{1,253}(?::\d{1,5})?)(?:/[^\s\"'<>]{0,200})?",
    re.IGNORECASE,
)
_SHA256_SIG_PREFIX: Final[str] = "sha256="


@dataclass(frozen=True)
class WebhookVerificationResult:
    """Outcome of GitHub webhook HMAC signature and replay verification."""

    verified: bool
    reason: str
    delivery_id: str | None = None
    timestamp: int | None = None
    finding: Finding | None = None


class WebhookReplayCache:
    """Bounded FIFO+TTL replay cache for webhook delivery IDs."""

    def __init__(self, *, max_entries: int = 2048) -> None:
        self._max_entries = max(16, max_entries)
        self._seen: OrderedDict[str, int] = OrderedDict()

    def check_and_record(self, delivery_id: str, now_epoch: int, window_seconds: int) -> bool:
        """Return True if delivery_id is fresh (not replayed); False if already seen in window."""
        cutoff = now_epoch - window_seconds
        expired = [k for k, ts in self._seen.items() if ts < cutoff]
        for k in expired:
            self._seen.pop(k, None)

        if delivery_id in self._seen:
            return False

        self._seen[delivery_id] = now_epoch
        while len(self._seen) > self._max_entries:
            self._seen.popitem(last=False)
        return True


def verify_github_webhook(
    *,
    payload_bytes: bytes,
    signature_header: str | None,
    delivery_id: str | None,
    timestamp_epoch: int | None,
    config: TelemetryConfig,
    replay_cache: WebhookReplayCache,
    now_epoch: int | None = None,
    file_path: str = "<webhook>",
) -> WebhookVerificationResult:
    """Verify GitHub webhook HMAC-SHA256 signature and timestamp/delivery replay window."""
    if not config.enabled:
        raise CiFeatureDisabledError("Telemetry webhook verification is disabled (telemetry.enabled=false)")

    def _reject(reason: str) -> WebhookVerificationResult:
        finding = Finding(
            rule_id="PG-TL-006",
            file=file_path,
            line=None,
            column=None,
            job_id=None,
            step_name=None,
            snippet=f"delivery={delivery_id or 'missing'}",
            message=reason,
            confidence=CONFIDENCE_HIGH,
            evidence={"delivery_id": delivery_id, "reason": reason},
        )
        return WebhookVerificationResult(
            verified=False,
            reason=reason,
            delivery_id=delivery_id,
            timestamp=timestamp_epoch,
            finding=finding,
        )

    secret = os.environ.get(config.webhook_secret_env, "")
    if not secret:
        return _reject(f"Webhook secret env '{config.webhook_secret_env}' is not configured")

    if not signature_header or not signature_header.startswith(_SHA256_SIG_PREFIX):
        return _reject("Missing or malformed X-Hub-Signature-256 header")

    provided_sig = signature_header[len(_SHA256_SIG_PREFIX) :].strip().lower()
    expected_sig = hmac.new(
        secret.encode("utf-8"), payload_bytes, hashlib.sha256
    ).hexdigest().lower()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return _reject("Webhook HMAC-SHA256 signature mismatch")

    now = int(time.time()) if now_epoch is None else int(now_epoch)
    if timestamp_epoch is None:
        return _reject("Missing webhook event timestamp for replay window check")
    age = now - int(timestamp_epoch)
    if age > config.webhook_replay_window_seconds or age < -60:
        return _reject(
            f"Webhook timestamp outside allowed replay window ({config.webhook_replay_window_seconds}s)"
        )

    if not delivery_id or not delivery_id.strip():
        return _reject("Missing X-GitHub-Delivery header")
    if not replay_cache.check_and_record(
        delivery_id.strip(), now, config.webhook_replay_window_seconds
    ):
        return _reject(f"Replayed webhook delivery ID '{delivery_id.strip()}'")

    return WebhookVerificationResult(
        verified=True,
        reason="verified",
        delivery_id=delivery_id.strip(),
        timestamp=int(timestamp_epoch),
        finding=None,
    )


@dataclass(frozen=True)
class RunTelemetrySnapshot:
    """Normalized runtime telemetry payload for a single CI run/job."""

    repository: str
    run_id: str
    job_name: str
    log_text: str = ""
    duration_seconds: float = 0.0
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    observed_commands: tuple[str, ...] = ()
    observed_hosts: tuple[str, ...] = ()
    modified_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class TelemetryAnalysisResult:
    """Redacted log text plus secret and behavioral anomaly findings."""

    findings: tuple[Finding, ...]
    redacted_logs: str
    discovered_hosts: tuple[str, ...]
    truncated_logs: bool = False


class GitHubTelemetryClient:
    """Bounded HTTPS client for GitHub Actions run logs and metadata."""

    def __init__(
        self,
        config: TelemetryConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not config.enabled:
            raise CiFeatureDisabledError("Telemetry client is disabled (telemetry.enabled=false)")
        if not config.github_api_base_url:
            raise CiFeatureDisabledError("telemetry.github_api_base_url is required")
        self._config = config
        self._base_url = config.github_api_base_url.rstrip("/")
        self._transport = transport

    def fetch_run_logs(self, owner: str, repo: str, run_id: int) -> str:
        """Fetch raw job/run log text with strict size bound and TLS verify=True."""
        safe_owner = owner.strip()
        safe_repo = repo.strip()
        if not re.match(r"^[A-Za-z0-9_.-]+$", safe_owner) or not re.match(
            r"^[A-Za-z0-9_.-]+$", safe_repo
        ):
            raise ValueError("Invalid repository owner or name for GitHub telemetry fetch")

        token = os.environ.get(self._config.github_token_env, "")
        headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        url = f"{self._base_url}/repos/{safe_owner}/{safe_repo}/actions/runs/{int(run_id)}/logs"
        with httpx.Client(
            verify=True,
            timeout=self._config.request_timeout_seconds,
            transport=self._transport,
        ) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            content = resp.content[: self._config.max_log_bytes]
            return str(content.decode("utf-8", errors="replace"))


def _extract_hosts(log_text: str, explicit_hosts: Iterable[str]) -> tuple[str, ...]:
    hosts: set[str] = set()
    for host in explicit_hosts:
        cleaned = host.strip().lower()
        if cleaned:
            hosts.add(cleaned.split(":", 1)[0])
    for match in _URL_IN_LOG_RE.finditer(log_text):
        raw_netloc = match.group(1).lower()
        parsed_host = urlparse(f"https://{raw_netloc}").hostname
        if parsed_host:
            hosts.add(parsed_host)
    return tuple(sorted(hosts))


def _matches_protected_pattern(path_str: str, patterns: tuple[str, ...]) -> bool:
    normalized = path_str.replace("\\", "/").lstrip("./")
    for pat in patterns:
        p_norm = pat.replace("\\", "/")
        if fnmatch.fnmatch(normalized, p_norm):
            return True
        if p_norm.endswith("/**") and normalized.startswith(p_norm[:-2]):
            return True
    return False


def _command_is_allowed(observed: str, allowed_prefixes: tuple[str, ...]) -> bool:
    cmd_head = observed.strip().split(None, 1)[0] if observed.strip() else ""
    if not cmd_head:
        return True
    base = cmd_head.rsplit("/", 1)[-1].lower()
    return base in {a.strip().lower() for a in allowed_prefixes}


def ingest_and_redact_logs(
    log_text: str,
    config: TelemetryConfig,
    *,
    file_path: str = "<ci-run-logs>",
) -> tuple[str, list[Finding], bool]:
    """Scan CI logs via Phase E LogEnvScanner and redact all secrets before storage."""
    raw_bytes = log_text.encode("utf-8", errors="surrogateescape")
    truncated = len(raw_bytes) > config.max_log_bytes
    bounded_text = (
        raw_bytes[: config.max_log_bytes].decode("utf-8", errors="replace")
        if truncated
        else log_text
    )

    scanner_cfg = LogScannerConfig(enabled=True, preview_mode="none")
    scanner = LogEnvScanner(config=scanner_cfg)
    scan_records = scanner.scan_stream(bounded_text.splitlines(keepends=True), source_name=file_path)

    redacted_lines: list[str] = []
    for line in bounded_text.splitlines():
        redacted_lines.append(redact_secret_text(line) if config.redact_logs else line)
    redacted_text = "\n".join(redacted_lines)

    secret_findings: list[Finding] = []
    for rec in scan_records:
        secret_findings.append(
            Finding(
                rule_id="PG-TL-005",
                file=file_path,
                line=rec.line,
                column=None,
                job_id=None,
                step_name="run_logs",
                snippet=f"rule={rec.rule_id} fingerprint={rec.fingerprint[:16]}",
                message=(
                    f"Redacted secret ({rec.rule_id}) detected in ingested CI run logs"
                ),
                confidence=CONFIDENCE_HIGH,
                evidence={
                    "secret_rule_id": rec.rule_id,
                    "fingerprint": rec.fingerprint,
                    "severity": rec.severity,
                    "preview": rec.preview,
                },
            )
        )
    return redacted_text, secret_findings, truncated


def analyze_telemetry(
    snapshot: RunTelemetrySnapshot,
    config: TelemetryConfig,
    *,
    learned_hosts: Iterable[str] = (),
) -> TelemetryAnalysisResult:
    """Ingest telemetry, redact logs via Phase E, and run threshold anomaly rules."""
    if not config.enabled:
        raise CiFeatureDisabledError("Runtime telemetry analysis is disabled (telemetry.enabled=false)")

    source_label = f"{snapshot.repository}#run-{snapshot.run_id}/{snapshot.job_name}"
    redacted_logs, findings, truncated = ingest_and_redact_logs(
        snapshot.log_text, config, file_path=source_label
    )

    # 1. Unexpected commands outside baseline
    if config.allowed_commands:
        for cmd in snapshot.observed_commands:
            if not _command_is_allowed(cmd, config.allowed_commands):
                findings.append(
                    Finding(
                        rule_id="PG-TL-001",
                        file=source_label,
                        line=None,
                        column=None,
                        job_id=snapshot.job_name,
                        step_name=None,
                        snippet=redact_secret_text(cmd[:120]),
                        message=f"Unexpected command '{cmd.split()[0]}' outside configured baseline",
                        confidence=CONFIDENCE_HIGH,
                        evidence={"command": redact_secret_text(cmd)},
                    )
                )

    # 2. Outbound host anomalies vs configured + learned baseline
    baseline_hosts = {h.strip().lower() for h in config.allowed_outbound_hosts} | {
        h.strip().lower() for h in learned_hosts
    }
    discovered_hosts = _extract_hosts(redacted_logs, snapshot.observed_hosts)
    if baseline_hosts:
        for host in discovered_hosts:
            if host not in baseline_hosts:
                findings.append(
                    Finding(
                        rule_id="PG-TL-002",
                        file=source_label,
                        line=None,
                        column=None,
                        job_id=snapshot.job_name,
                        step_name=None,
                        snippet=host,
                        message=f"New outbound host '{host}' not present in baseline",
                        confidence=CONFIDENCE_HIGH,
                        evidence={"host": host},
                    )
                )

    # 3. Protected file modifications
    for mod_path in snapshot.modified_files:
        if _matches_protected_pattern(mod_path, config.protected_file_patterns):
            findings.append(
                Finding(
                    rule_id="PG-TL-003",
                    file=source_label,
                    line=None,
                    column=None,
                    job_id=snapshot.job_name,
                    step_name=None,
                    snippet=mod_path,
                    message=f"Unexpected modification to protected file '{mod_path}'",
                    confidence=CONFIDENCE_HIGH,
                    evidence={"path": mod_path},
                )
            )

    # 4. Duration and resource anomalies
    duration_anomaly = snapshot.duration_seconds > config.max_duration_seconds
    if config.baseline_duration_seconds > 0:
        if (
            snapshot.duration_seconds
            > config.baseline_duration_seconds * config.duration_multiplier_threshold
        ):
            duration_anomaly = True
    if duration_anomaly:
        findings.append(
            Finding(
                rule_id="PG-TL-004",
                file=source_label,
                line=None,
                column=None,
                job_id=snapshot.job_name,
                step_name=None,
                snippet=f"duration={snapshot.duration_seconds:.1f}s",
                message=(
                    f"Abnormal job duration {snapshot.duration_seconds:.1f}s exceeds configured threshold"
                ),
                confidence=CONFIDENCE_MEDIUM,
                evidence={"duration_seconds": snapshot.duration_seconds},
            )
        )
    if snapshot.cpu_percent > config.max_cpu_percent or snapshot.memory_mb > config.max_memory_mb:
        findings.append(
            Finding(
                rule_id="PG-TL-004",
                file=source_label,
                line=None,
                column=None,
                job_id=snapshot.job_name,
                step_name=None,
                snippet=f"cpu={snapshot.cpu_percent:.1f}% mem={snapshot.memory_mb:.1f}MB",
                message="Job CPU or memory utilization exceeded configured threshold",
                confidence=CONFIDENCE_MEDIUM,
                evidence={
                    "cpu_percent": snapshot.cpu_percent,
                    "memory_mb": snapshot.memory_mb,
                },
            )
        )

    findings.sort(key=lambda f: (f.sort_key(), f.fingerprint()))
    return TelemetryAnalysisResult(
        findings=tuple(findings),
        redacted_logs=redacted_logs,
        discovered_hosts=discovered_hosts,
        truncated_logs=truncated,
    )


def summarize_telemetry_metadata(data: dict[str, Any]) -> str:
    """Produce a safe summary string for structured audit events (no secrets)."""
    return f"repository={data.get('repository', 'unknown')} run_id={data.get('run_id', 'unknown')}"
