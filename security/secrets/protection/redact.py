"""Mandatory secret redaction for logs, exceptions, tracebacks, and salted fingerprints."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import traceback
from collections.abc import Iterable

_CTRL_OR_BIDI_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_KNOWN_SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|"
    r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{12,}|xox[baprs]-[A-Za-z0-9-]{8,}|"
    r"https://hooks\.slack(?:-gov)?\.com/services/[A-Za-z0-9/]+|"
    r"-----BEGIN [A-Z0-9 ]{0,24}PRIVATE KEY-----)"
)
_KV_RE = re.compile(
    r"(?i)\b(authorization|token|secret|password|passwd|api[_-]?key|x-vault-token)\b\s*([:=])\s*['\"]?([^\s,'\";\)]+)['\"]?"
)
_BEARER_RE = re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._\-+/=]{6,}", re.IGNORECASE)


def redact_secret_text(text: str | None, extra_secrets: Iterable[str] = ()) -> str:
    """Scrub secret tokens, explicit values, and control characters from text."""
    if not text:
        return ""
    cleaned = _CTRL_OR_BIDI_RE.sub("", str(text))
    for secret in extra_secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = _KNOWN_SECRET_RE.sub("[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub(lambda m: f"{m.group(1)} [REDACTED]", cleaned)
    cleaned = _KV_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", cleaned)
    return cleaned


def redact_exception_and_traceback(exc: BaseException, extra_secrets: Iterable[str] = ()) -> str:
    """Format an exception and traceback with all secret values scrubbed."""
    raw_tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return redact_secret_text(raw_tb, extra_secrets)


def salted_fingerprint(rule_id: str, raw_secret: str, salt: bytes) -> str:
    """Compute a deterministic HMAC-SHA256 dedup fingerprint without revealing the secret."""
    msg = f"{rule_id}\0{raw_secret}".encode("utf-8", errors="replace")
    return hmac.new(salt, msg, hashlib.sha256).hexdigest()


class SecretRedactingFilter(logging.Filter):
    """Logging filter that guarantees logs and formatted tracebacks redact secrets."""

    def __init__(self, extra_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._extra = tuple(s for s in extra_secrets if s)

    def add_secret(self, secret: str) -> None:
        if secret and len(secret) >= 4 and secret not in self._extra:
            self._extra = (*self._extra, secret)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = redact_secret_text(rendered, self._extra)
            record.args = ()
            if record.exc_info and record.exc_info[1] is not None:
                record.exc_text = redact_exception_and_traceback(record.exc_info[1], self._extra)
                record.exc_info = None
        except Exception:
            record.msg = "[REDACTED LOG RECORD]"
            record.args = ()
            record.exc_info = None
        return True


def resolve_fingerprint_salt(env_var_name: str) -> bytes:
    """Resolve HMAC fingerprint salt from env var, or generate a fresh ephemeral random salt."""
    if env_var_name:
        env_val = os.getenv(env_var_name, "").strip()
        if env_val:
            return env_val.encode("utf-8")
    return os.urandom(32)
