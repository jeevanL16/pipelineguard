"""Token and secret redaction utilities for incident response logs and evidence."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

_CTRL_OR_BIDI_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/\s:@]+):([^/\s@]+)@", re.IGNORECASE)
_BEARER_RE = re.compile(
    r"(Bearer|Basic|Token)\s+[A-Za-z0-9._\-+/=]{6,}",
    re.IGNORECASE,
)
_KNOWN_TOKEN_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9_]{8,}|github_pat_[A-Za-z0-9_]{12,}|"
    r"sk_(?:live|test)_[A-Za-z0-9]{8,}|xox[baprs]-[A-Za-z0-9-]{8,}|"
    r"https://hooks\.slack(?:-gov)?\.com/services/[A-Za-z0-9/]+)",
    re.IGNORECASE,
)
_KV_SECRET_RE = re.compile(
    r"(?i)\b(authorization|token|secret|password|api[_-]?key|webhook)\s*([:=])\s*['\"]?([^\s,'\";\)]+)['\"]?"
)

_SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "password",
        "api_key",
        "apikey",
        "webhook",
        "webhook_url",
        "private_key",
        "cookie",
        "set-cookie",
    }
)


def redact_secrets(text: str | None, extra_secrets: Iterable[str] = ()) -> str:
    """Scrub control characters, known token formats, and explicit secret values."""
    if not text:
        return ""
    cleaned = _CTRL_OR_BIDI_RE.sub("", str(text))
    for secret in extra_secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = _URL_CREDENTIALS_RE.sub(r"\1[REDACTED]@", cleaned)
    cleaned = _KNOWN_TOKEN_RE.sub("[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub(lambda match: f"{match.group(1)} [REDACTED]", cleaned)
    cleaned = _KV_SECRET_RE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", cleaned)
    return cleaned


def redact_mapping(data: Mapping[str, Any], extra_secrets: Iterable[str] = ()) -> dict[str, Any]:
    """Recursively redact values in nested dictionaries and lists."""
    secrets_tuple = tuple(s for s in extra_secrets if s)
    return _redact_dict(data, secrets_tuple)


def _redact_dict(data: Mapping[str, Any], extra_secrets: tuple[str, ...]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in data.items():
        key_str = str(key)
        if key_str.lower() in _SENSITIVE_KEYS:
            result[key_str] = "[REDACTED]"
        else:
            result[key_str] = _redact_value(value, extra_secrets)
    return result


def _redact_value(value: Any, extra_secrets: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return redact_secrets(value, extra_secrets)
    if isinstance(value, Mapping):
        return _redact_dict(value, extra_secrets)
    if isinstance(value, list):
        return [_redact_value(item, extra_secrets) for item in value]
    if isinstance(value, tuple):
        return [_redact_value(item, extra_secrets) for item in value]
    return value
