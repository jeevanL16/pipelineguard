"""Bounded-memory streaming log, file, stdin, and environment secret scanner (no gitleaks binary required)."""

from __future__ import annotations

import codecs
import logging
import math
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from security.secrets.protection.config import LogScannerConfig
from security.secrets.protection.redact import (
    SecretRedactingFilter,
    redact_exception_and_traceback,
    resolve_fingerprint_salt,
    salted_fingerprint,
)
from security.secrets.protection.secrets_bridge import (
    build_secret_event,
    get_action,
    get_severity,
    mask_secret_preview,
)

_logger = logging.getLogger("pipelineguard.secrets.log_scanner")

# ReDoS-safe compiled rules with strictly bounded quantifiers and zero nested repetition.
# Rule IDs align with security/secrets/severity.py where applicable.
_PATTERN_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws-access-token", re.compile(r"\b((?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16})\b")),
    ("github-pat", re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{20,255})\b")),
    ("github-fine-grained-pat", re.compile(r"\b(github_pat_[A-Za-z0-9_]{20,255})\b")),
    ("stripe-access-token", re.compile(r"\b((?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,128})\b")),
    (
        "private-key",
        re.compile(r"(-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----)"),
    ),
    ("slack-token", re.compile(r"\b(xox[baprs]-[A-Za-z0-9-]{10,128})\b")),
    (
        "slack-webhook",
        re.compile(
            r"(https://hooks\.slack(?:-gov)?\.com/services/"
            r"[A-Za-z0-9]{8,24}/[A-Za-z0-9]{8,24}/[A-Za-z0-9]{16,40})"
        ),
    ),
    (
        "generic-api-key",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|token|password|passwd|auth[_-]?token|client[_-]?secret)"
            r"\b\s{0,4}[:=]\s{0,4}[\"']?([A-Za-z0-9._\-+/=]{12,128})[\"']?"
        ),
    ),
)

_CANDIDATE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{16,254}={0,2}")
_HEX_HASH_RE = re.compile(r"^(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{40}|[0-9a-fA-F]{64}|[0-9a-fA-F]{128})$")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_LOCKFILE_INTEGRITY_RE = re.compile(r"^sha(?:256|384|512)-[A-Za-z0-9+/=]{32,128}$")
_BENIGN_DATA_URI_PREFIX_RE = re.compile(r"data:image/[a-zA-Z0-9+.-]{1,20};base64,[A-Za-z0-9+/=]{16,512}")
_ENV_BENIGN_VALUES = frozenset({"true", "false", "0", "1", "yes", "no", "none", "null", "development", "production"})


@dataclass(frozen=True)
class SecretFindingRecord:
    """Safe, secret-free finding metadata returned by LogEnvScanner."""

    rule_id: str
    severity: str
    action: str
    file: str
    line: int | None
    fingerprint: str
    preview: str
    env_key: str | None = None
    event: dict[str, Any] | None = None


def shannon_entropy(value: str) -> float:
    """Compute Shannon entropy in bits per character."""
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_false_positive_token(token: str) -> bool:
    """Filter common non-secret high-entropy strings (hashes, UUIDs, lockfile integrity strings)."""
    if _HEX_HASH_RE.fullmatch(token):
        return True
    if _UUID_RE.fullmatch(token):
        return True
    if _LOCKFILE_INTEGRITY_RE.fullmatch(token):
        return True
    if len(set(token)) <= 4:
        return True
    has_lower = any(ch.islower() for ch in token)
    has_upper = any(ch.isupper() for ch in token)
    has_digit = any(ch.isdigit() for ch in token)
    if (int(has_lower) + int(has_upper) + int(has_digit)) < 2:
        return True
    return False


class LogEnvScanner:
    """Streaming secret scanner for logs, files, stdin, and environment maps."""

    def __init__(self, config: LogScannerConfig, *, repository: str = "pipelineguard", branch: str | None = None) -> None:
        self._config = config
        self._repository = repository
        self._branch = branch
        self._salt = resolve_fingerprint_salt(config.fingerprint_salt_env_var)
        self._allow_res = tuple(re.compile(pat) for pat in config.allowlist_regexes)
        self._log_filter = SecretRedactingFilter()

    def _is_path_allowlisted(self, source_name: str) -> bool:
        norm = source_name.replace("\\", "/")
        return any(prefix in norm for prefix in self._config.allowlist_paths)

    def _is_value_allowlisted(self, candidate: str) -> bool:
        return any(regex.search(candidate) is not None for regex in self._allow_res)

    def _record_finding(
        self,
        *,
        rule_id: str,
        raw_secret: str,
        source_name: str,
        line_number: int | None,
        env_key: str | None,
        seen_fingerprints: set[str],
        findings: list[SecretFindingRecord],
    ) -> None:
        if len(findings) >= self._config.max_findings:
            return
        if self._is_value_allowlisted(raw_secret):
            return
        fp = salted_fingerprint(rule_id, raw_secret, self._salt)
        if fp in seen_fingerprints:
            return
        seen_fingerprints.add(fp)
        self._log_filter.add_secret(raw_secret)

        severity = get_severity(rule_id)
        action = get_action(severity)
        preview = mask_secret_preview(raw_secret, mode=self._config.preview_mode)
        event = build_secret_event(
            rule_id=rule_id,
            file_path=source_name,
            line=line_number,
            repository=self._repository,
            branch=self._branch,
            source_name="log-scanner",
            fingerprint=fp,
            preview=preview if self._config.preview_mode == "masked" else None,
        )
        findings.append(
            SecretFindingRecord(
                rule_id=rule_id,
                severity=severity,
                action=action,
                file=source_name,
                line=line_number,
                fingerprint=fp,
                preview=preview,
                env_key=env_key,
                event=event,
            )
        )

    def _scan_text_window(
        self,
        text: str,
        *,
        source_name: str,
        line_number: int | None,
        seen_fingerprints: set[str],
        findings: list[SecretFindingRecord],
    ) -> None:
        if not text:
            return
        scrubbed_for_entropy = _BENIGN_DATA_URI_PREFIX_RE.sub(" ", text)

        for rule_id, regex in _PATTERN_RULES:
            for match in regex.finditer(text):
                raw_secret = match.group(1) if match.lastindex else match.group(0)
                if raw_secret:
                    self._record_finding(
                        rule_id=rule_id,
                        raw_secret=raw_secret,
                        source_name=source_name,
                        line_number=line_number,
                        env_key=None,
                        seen_fingerprints=seen_fingerprints,
                        findings=findings,
                    )

        min_len = self._config.min_entropy_token_length
        max_len = self._config.max_entropy_token_length
        for match in _CANDIDATE_TOKEN_RE.finditer(scrubbed_for_entropy):
            token = match.group(0)
            if not (min_len <= len(token) <= max_len):
                continue
            if _is_false_positive_token(token):
                continue
            if shannon_entropy(token) >= self._config.entropy_threshold:
                self._record_finding(
                    rule_id="high-entropy-secret",
                    raw_secret=token,
                    source_name=source_name,
                    line_number=line_number,
                    env_key=None,
                    seen_fingerprints=seen_fingerprints,
                    findings=findings,
                )

    def scan_stream(
        self,
        chunks: Iterable[str | bytes],
        *,
        source_name: str = "<stream>",
    ) -> list[SecretFindingRecord]:
        """Scan a streaming iterator of str or bytes chunks with bounded memory."""
        if not self._config.enabled or self._is_path_allowlisted(source_name):
            return []

        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        max_len = self._config.max_line_length
        overlap = min(self._config.chunk_overlap_chars, max_len // 2)
        buffer = ""
        line_num = 1
        seen_fps: set[str] = set()
        findings: list[SecretFindingRecord] = []

        def _process_segment(seg: str, cur_line: int) -> None:
            try:
                self._scan_text_window(
                    seg,
                    source_name=source_name,
                    line_number=cur_line,
                    seen_fingerprints=seen_fps,
                    findings=findings,
                )
            except Exception as exc:  # pragma: no cover
                safe_err = redact_exception_and_traceback(exc)
                _logger.warning("log_scanner window error source=%s line=%s err=%s", source_name, cur_line, safe_err)

        for raw_chunk in chunks:
            text_chunk = (
                decoder.decode(raw_chunk, final=False)
                if isinstance(raw_chunk, (bytes, bytearray))
                else str(raw_chunk)
            )
            if not text_chunk:
                continue
            buffer += text_chunk.replace("\r\n", "\n").replace("\r", "\n")

            while "\n" in buffer:
                nl_idx = buffer.index("\n")
                if nl_idx <= max_len:
                    line = buffer[:nl_idx]
                    _process_segment(line, line_num)
                    buffer = buffer[nl_idx + 1 :]
                    line_num += 1
                else:
                    # Huge line exceeding max_line_length: scan bounded window with sliding overlap
                    window = buffer[:max_len]
                    _process_segment(window, line_num)
                    buffer = buffer[max_len - overlap :]
                if len(findings) >= self._config.max_findings:
                    return findings

            while len(buffer) >= max_len:
                window = buffer[:max_len]
                _process_segment(window, line_num)
                buffer = buffer[max_len - overlap :]
                if len(findings) >= self._config.max_findings:
                    return findings

        tail = decoder.decode(b"", final=True)
        if tail:
            buffer += tail
        if buffer and len(findings) < self._config.max_findings:
            _process_segment(buffer[:max_len], line_num)

        return findings

    def scan_file(self, path: str | Path, *, read_chunk_bytes: int = 4096) -> list[SecretFindingRecord]:
        """Stream a file in bounded binary chunks without loading it all into memory."""
        if not self._config.enabled:
            return []
        target = Path(path)
        if target.is_symlink() or not target.is_file():
            raise ValueError(f"Scan target must be a regular non-symlink file: {target}")

        def _file_chunks() -> Iterator[bytes]:
            with target.open("rb") as handle:
                while chunk := handle.read(read_chunk_bytes):
                    yield chunk

        return self.scan_stream(_file_chunks(), source_name=str(target))

    def scan_stdin(self, *, read_chunk_chars: int = 4096) -> list[SecretFindingRecord]:
        """Scan standard input incrementally."""
        def _stdin_chunks() -> Iterator[str]:
            while chunk := sys.stdin.read(read_chunk_chars):
                yield chunk

        return self.scan_stream(_stdin_chunks(), source_name="<stdin>")

    def scan_env_map(
        self,
        env_map: Mapping[str, str],
        *,
        source_name: str = "<env>",
    ) -> list[SecretFindingRecord]:
        """Scan environment variables using value patterns, entropy, and key-name hints."""
        if not self._config.enabled:
            return []
        allow_keys = {k.strip().upper() for k in self._config.env_key_allowlist}
        hints = tuple(h.strip().upper() for h in self._config.env_key_hints if h.strip())
        seen_fps: set[str] = set()
        findings: list[SecretFindingRecord] = []

        for key, raw_val in env_map.items():
            if len(findings) >= self._config.max_findings:
                break
            key_str = str(key).strip()
            val_str = str(raw_val).strip()
            if not key_str or not val_str:
                continue
            key_upper = key_str.upper()
            if key_upper in allow_keys:
                continue

            before_count = len(findings)
            self._scan_text_window(
                val_str,
                source_name=f"{source_name}:{key_str}",
                line_number=None,
                seen_fingerprints=seen_fps,
                findings=findings,
            )
            if len(findings) == before_count and any(h in key_upper for h in hints):
                if len(val_str) >= 8 and val_str.lower() not in _ENV_BENIGN_VALUES:
                    self._record_finding(
                        rule_id="env-secret-hint",
                        raw_secret=val_str,
                        source_name=f"{source_name}:{key_str}",
                        line_number=None,
                        env_key=key_str,
                        seen_fingerprints=seen_fps,
                        findings=findings,
                    )

        return findings
