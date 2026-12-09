"""Read-only bridge reusing security/secrets/{events,masking,severity}.py without modifying them."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

_SECRETS_DIR = Path(__file__).resolve().parents[1]


def _load_legacy(module_name: str) -> Any:
    if str(_SECRETS_DIR) not in sys.path:
        sys.path.insert(0, str(_SECRETS_DIR))
    path = _SECRETS_DIR / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"_pg_legacy_secrets_{module_name}", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise ImportError(f"Unable to load legacy secrets module {module_name}")
    mod: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_SEVERITY_MOD = _load_legacy("severity")
_MASKING_MOD = _load_legacy("masking")
_EVENTS_MOD = _load_legacy("events")


def get_severity(rule_id: str) -> str:
    """Delegate rule severity lookup to unmodified security/secrets/severity.py."""
    return str(_SEVERITY_MOD.get_severity(rule_id))


def get_action(severity: str) -> str:
    """Delegate remediation action lookup to unmodified security/secrets/severity.py."""
    return str(_SEVERITY_MOD.get_action(severity))


def mask_secret_preview(raw_secret: str, *, mode: str = "none") -> str:
    """Return strict redaction placeholder by default or 4+3 legacy mask when explicitly enabled."""
    if mode != "masked":
        return "[REDACTED]"
    return str(_MASKING_MOD.mask_secret(raw_secret))


def build_secret_event(
    *,
    rule_id: str,
    file_path: str,
    line: int | None,
    repository: str = "pipelineguard",
    branch: str | None = None,
    source_name: str = "log-scanner",
    fingerprint: str | None = None,
    preview: str | None = None,
) -> dict[str, Any]:
    """Build common PipelineGuard secret_exposure event via unmodified events.py."""
    event: dict[str, Any] = _EVENTS_MOD.build_event(
        {
            "RuleID": rule_id,
            "File": file_path,
            "StartLine": line,
        },
        repository=repository,
        branch=branch,
    )
    event["source"] = source_name
    meta = dict(event.get("metadata") or {})
    meta["detector"] = source_name
    if fingerprint is not None:
        meta["fingerprint"] = fingerprint
    if preview is not None:
        meta["preview"] = preview
    event["metadata"] = meta
    return event
