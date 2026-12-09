"""Dependency vetting: CycloneDX SBOM generation/ingestion, SHA policy, and OSV lookups."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import httpx

from security.ci.config import CiFeatureDisabledError, DependencyVettingConfig
from security.workflow.finding import CONFIDENCE_HIGH, Finding
from security.workflow.models import Workflow

_HEX40_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-fA-F]{40}$")
_DOCKER_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"@sha256:[0-9a-fA-F]{64}$")
_PURL_RE: Final[re.Pattern[str]] = re.compile(
    r"^pkg:([A-Za-z0-9._-]+)/([^@?#/]+(?:/[^@?#/]+)?)(?:@([^\s?#]+))?"
)

_PURL_TYPE_TO_ECOSYSTEM: Final[dict[str, str]] = {
    "pypi": "PyPI",
    "npm": "npm",
    "golang": "Go",
    "maven": "Maven",
    "cargo": "crates.io",
    "nuget": "NuGet",
    "github": "GitHub Actions",
}


@dataclass(frozen=True)
class SbomComponent:
    """Normalized CycloneDX component coordinate (no repo content)."""

    name: str
    version: str
    ecosystem: str
    purl: str = ""
    sha256: str = ""


@dataclass(frozen=True)
class SbomIngestionResult:
    """Outcome of parsing and validating a CycloneDX JSON SBOM."""

    ok: bool
    components: tuple[SbomComponent, ...] = field(default_factory=tuple)
    error: str | None = None
    finding: Finding | None = None


@dataclass(frozen=True)
class VulnerabilityMatch:
    """Single matched vulnerability advisory for an SBOM component."""

    component: SbomComponent
    advisory_id: str
    summary: str
    severity: str = "HIGH"
    source: str = "offline-cache"


@dataclass(frozen=True)
class VettingResult:
    """Combined pinned-reference + SBOM + OSV dependency vetting outcome."""

    findings: tuple[Finding, ...]
    components: tuple[SbomComponent, ...]
    vulnerabilities: tuple[VulnerabilityMatch, ...]
    used_offline_fallback: bool = False
    degraded_reason: str | None = None


def _parse_purl_coords(purl: str) -> tuple[str, str, str]:
    m = _PURL_RE.match(purl.strip())
    if not m:
        return "", "", ""
    ptype, name, ver = m.group(1).lower(), m.group(2), m.group(3) or ""
    ecosystem = _PURL_TYPE_TO_ECOSYSTEM.get(ptype, ptype)
    return ecosystem, name, ver


def generate_cyclonedx_sbom(
    components: list[SbomComponent],
    *,
    tool_name: str = "PipelineGuard",
) -> str:
    """Generate a valid CycloneDX 1.5 JSON SBOM containing only package metadata."""
    cdx_components: list[dict[str, Any]] = []
    for comp in components:
        entry: dict[str, Any] = {
            "type": "library",
            "name": comp.name,
            "version": comp.version,
        }
        if comp.purl:
            entry["purl"] = comp.purl
        if comp.sha256:
            entry["hashes"] = [{"alg": "SHA-256", "content": comp.sha256}]
        cdx_components.append(entry)

    doc: dict[str, Any] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "tools": [{"vendor": "PipelineGuard", "name": tool_name}],
        },
        "components": cdx_components,
    }
    return json.dumps(doc, indent=2, sort_keys=True)


def ingest_cyclonedx_sbom(
    raw_input: str | bytes,
    *,
    config: DependencyVettingConfig,
    file_path: str = "sbom.cdx.json",
) -> SbomIngestionResult:
    """Validate and ingest a bounded CycloneDX JSON SBOM, failing closed if malformed."""
    if not config.enabled:
        raise CiFeatureDisabledError("Dependency vetting is disabled (vetting.enabled=false)")

    def _fail(msg: str) -> SbomIngestionResult:
        finding = Finding(
            rule_id="PG-DV-003",
            file=file_path,
            line=None,
            column=None,
            job_id=None,
            step_name=None,
            snippet=file_path,
            message=msg,
            confidence=CONFIDENCE_HIGH,
        )
        return SbomIngestionResult(ok=False, components=(), error=msg, finding=finding)

    raw_bytes = (
        raw_input
        if isinstance(raw_input, bytes)
        else raw_input.encode("utf-8", errors="surrogateescape")
    )
    if len(raw_bytes) > config.max_sbom_bytes:
        return _fail(
            f"CycloneDX SBOM exceeds max_sbom_bytes ({len(raw_bytes)} > {config.max_sbom_bytes})"
        )
    try:
        decoded = raw_bytes.decode("utf-8")
        data = json.loads(decoded)
    except (UnicodeDecodeError, ValueError) as exc:
        return _fail(f"Malformed CycloneDX JSON SBOM: {exc}")

    if not isinstance(data, dict):
        return _fail("CycloneDX SBOM root must be a JSON object")
    if data.get("bomFormat") != "CycloneDX" or not isinstance(data.get("specVersion"), str):
        return _fail("JSON document is not a valid CycloneDX SBOM (bomFormat/specVersion invalid)")

    raw_comps = data.get("components")
    if raw_comps is None:
        raw_comps = []
    if not isinstance(raw_comps, list):
        return _fail("CycloneDX 'components' field must be an array")

    parsed: list[SbomComponent] = []
    for item in raw_comps:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            return _fail("CycloneDX component entry is missing required string 'name'")
        name = item["name"].strip()
        version = str(item.get("version") or "").strip()
        purl = str(item.get("purl") or "").strip()
        ecosystem = ""
        if purl:
            p_eco, _, p_ver = _parse_purl_coords(purl)
            ecosystem = p_eco
            if not version and p_ver:
                version = p_ver
        if not ecosystem:
            ecosystem = "generic"

        sha256_val = ""
        hashes = item.get("hashes")
        if isinstance(hashes, list):
            for h in hashes:
                if isinstance(h, dict) and str(h.get("alg", "")).upper() == "SHA-256":
                    sha256_val = str(h.get("content") or "")
                    break

        parsed.append(
            SbomComponent(
                name=name,
                version=version,
                ecosystem=ecosystem,
                purl=purl,
                sha256=sha256_val,
            )
        )

    return SbomIngestionResult(ok=True, components=tuple(parsed), error=None, finding=None)


def is_pinned_dependency_reference(ref: str, *, allowed_prefixes: tuple[str, ...] = ()) -> bool:
    """Return True if CI action/image/orb reference uses local path, 40-hex SHA, or sha256 digest."""
    stripped = ref.strip()
    if not stripped:
        return False
    if stripped.startswith(("./", "../")):
        return True
    if any(stripped.startswith(prefix) for prefix in allowed_prefixes):
        return True
    if stripped.startswith("docker://") or _DOCKER_DIGEST_RE.search(stripped):
        return bool(_DOCKER_DIGEST_RE.search(stripped))
    if "@" in stripped:
        _, _, ver = stripped.rpartition("@")
        return bool(_HEX40_RE.match(ver.strip()))
    return False


def check_pinned_references(
    refs: list[tuple[str, int | None, str | None]],
    *,
    file_path: str,
    config: DependencyVettingConfig,
) -> list[Finding]:
    """Verify `(reference, line, job_id)` tuples against pinned-SHA / digest policy."""
    if not config.enabled:
        raise CiFeatureDisabledError("Dependency vetting is disabled (vetting.enabled=false)")
    if not config.require_pinned_sha:
        return []
    findings: list[Finding] = []
    for ref, line, job_id in refs:
        if not is_pinned_dependency_reference(
            ref, allowed_prefixes=config.allowed_unpinned_prefixes
        ):
            findings.append(
                Finding(
                    rule_id="PG-DV-001",
                    file=file_path,
                    line=line,
                    column=None,
                    job_id=job_id,
                    step_name=None,
                    snippet=ref[:160],
                    message=f"Dependency reference '{ref}' is not pinned to a full SHA or sha256 digest",
                    confidence=CONFIDENCE_HIGH,
                    evidence={"reference": ref},
                )
            )
    return findings


def extract_workflow_dependency_refs(workflow: Workflow) -> list[tuple[str, int | None, str | None]]:
    """Collect third-party `uses:` references from a normalized Workflow."""
    refs: list[tuple[str, int | None, str | None]] = []
    for job in workflow.jobs:
        if job.uses:
            refs.append((job.uses, job.line, job.id))
        for step in job.steps:
            if step.uses:
                refs.append((step.uses, step.line, job.id))
    return refs


def _load_offline_cache(path_str: str) -> dict[str, list[dict[str, Any]]]:
    if not path_str.strip():
        return {}
    p = Path(path_str)
    if not p.is_file():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return {
        str(k): v for k, v in data.items() if isinstance(v, list)
    }


def _cache_key(comp: SbomComponent) -> str:
    return f"{comp.ecosystem}:{comp.name}@{comp.version}".lower()


def _lookup_offline(
    components: tuple[SbomComponent, ...],
    cache_map: dict[str, list[dict[str, Any]]],
) -> list[VulnerabilityMatch]:
    matches: list[VulnerabilityMatch] = []
    for comp in components:
        for adv in cache_map.get(_cache_key(comp), []):
            matches.append(
                VulnerabilityMatch(
                    component=comp,
                    advisory_id=str(adv.get("id") or "OFFLINE-UNKNOWN"),
                    summary=str(adv.get("summary") or "Cached vulnerability advisory"),
                    severity=str(adv.get("severity") or "HIGH"),
                    source="offline-cache",
                )
            )
    return matches


def vet_dependencies(
    *,
    sbom_input: str | bytes | None = None,
    workflow: Workflow | None = None,
    config: DependencyVettingConfig,
    file_path: str = "sbom.cdx.json",
    offline_cache: dict[str, list[dict[str, Any]]] | None = None,
    transport: httpx.BaseTransport | None = None,
) -> VettingResult:
    """Run CycloneDX SBOM vetting, pinned-SHA policy, and optional OSV lookup."""
    if not config.enabled:
        raise CiFeatureDisabledError("Dependency vetting is disabled (vetting.enabled=false)")

    findings: list[Finding] = []
    components: tuple[SbomComponent, ...] = ()
    if workflow is not None:
        refs = extract_workflow_dependency_refs(workflow)
        findings.extend(check_pinned_references(refs, file_path=workflow.path, config=config))

    if sbom_input is not None:
        sbom_res = ingest_cyclonedx_sbom(sbom_input, config=config, file_path=file_path)
        if not sbom_res.ok:
            if sbom_res.finding is not None:
                findings.append(sbom_res.finding)
            findings.sort(key=lambda f: (f.sort_key(), f.fingerprint()))
            return VettingResult(
                findings=tuple(findings),
                components=(),
                vulnerabilities=(),
                used_offline_fallback=False,
                degraded_reason=sbom_res.error,
            )
        components = sbom_res.components

    resolved_cache = (
        dict(offline_cache)
        if offline_cache is not None
        else _load_offline_cache(config.offline_cache_path)
    )

    vulns: list[VulnerabilityMatch] = []
    used_offline_fallback = False
    degraded_reason: str | None = None

    queryable = [c for c in components if c.version and c.ecosystem != "generic"]
    live_osv_active = (
        config.osv_enabled and not config.offline_only and bool(config.osv_api_url.strip())
    )

    if queryable and live_osv_active:
        try:
            with httpx.Client(
                verify=True,
                timeout=config.osv_timeout_seconds,
                transport=transport,
            ) as client:
                for start in range(0, len(queryable), config.osv_batch_size):
                    batch = queryable[start : start + config.osv_batch_size]
                    # Strictly package coordinates only; never repo contents or secrets.
                    payload = {
                        "queries": [
                            {
                                "package": {"name": comp.name, "ecosystem": comp.ecosystem},
                                "version": comp.version,
                            }
                            for comp in batch
                        ]
                    }
                    resp = client.post(config.osv_api_url, json=payload)
                    resp.raise_for_status()
                    body = resp.json()
                    results = body.get("results", []) if isinstance(body, dict) else []
                    for idx, comp in enumerate(batch):
                        res_entry = results[idx] if idx < len(results) and isinstance(results[idx], dict) else {}
                        for adv in res_entry.get("vulns", []):
                            if isinstance(adv, dict):
                                vulns.append(
                                    VulnerabilityMatch(
                                        component=comp,
                                        advisory_id=str(adv.get("id") or "OSV-UNKNOWN"),
                                        summary=str(adv.get("summary") or "OSV vulnerability"),
                                        severity="HIGH",
                                        source="osv-api",
                                    )
                                )
        except (httpx.HTTPError, ValueError) as exc:
            used_offline_fallback = True
            degraded_reason = f"OSV lookup failed ({type(exc).__name__}); used offline cache fallback"
            vulns.extend(_lookup_offline(components, resolved_cache))
    elif components:
        used_offline_fallback = bool(resolved_cache)
        vulns.extend(_lookup_offline(components, resolved_cache))

    for match in vulns:
        findings.append(
            Finding(
                rule_id="PG-DV-002",
                file=file_path,
                line=None,
                column=None,
                job_id=None,
                step_name=None,
                snippet=f"{match.component.ecosystem}:{match.component.name}@{match.component.version}",
                message=(
                    f"Vulnerable dependency {match.component.name}@{match.component.version}: "
                    f"{match.advisory_id} ({match.summary})"
                ),
                confidence=CONFIDENCE_HIGH,
                evidence={
                    "advisory_id": match.advisory_id,
                    "ecosystem": match.component.ecosystem,
                    "package": match.component.name,
                    "version": match.component.version,
                    "source": match.source,
                },
            )
        )

    findings.sort(key=lambda f: (f.sort_key(), f.fingerprint()))
    return VettingResult(
        findings=tuple(findings),
        components=components,
        vulnerabilities=tuple(vulns),
        used_offline_fallback=used_offline_fallback,
        degraded_reason=degraded_reason,
    )
