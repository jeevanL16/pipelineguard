"""Tests for Phase F CycloneDX SBOM vetting, SHA pinning, and OSV offline fallback."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from security.ci import (
    CiFeatureDisabledError,
    DependencyVettingConfig,
    SbomComponent,
    generate_cyclonedx_sbom,
    ingest_cyclonedx_sbom,
    vet_dependencies,
)
from security.workflow.models import Job, Step, Workflow


def test_cyclonedx_round_trip_and_malformed_limits() -> None:
    cfg = DependencyVettingConfig(enabled=True, max_sbom_bytes=4096)
    comps = [
        SbomComponent(
            name="httpx",
            version="0.28.1",
            ecosystem="PyPI",
            purl="pkg:pypi/httpx@0.28.1",
            sha256="a" * 64,
        )
    ]
    raw_bom = generate_cyclonedx_sbom(comps)
    res = ingest_cyclonedx_sbom(raw_bom, config=cfg)
    assert res.ok
    assert len(res.components) == 1
    assert res.components[0].ecosystem == "PyPI"
    assert res.components[0].sha256 == "a" * 64

    bad_json = ingest_cyclonedx_sbom("{bad json", config=cfg)
    assert not bad_json.ok and bad_json.finding is not None
    assert bad_json.finding.rule_id == "PG-DV-003"

    wrong_fmt = ingest_cyclonedx_sbom('{"bomFormat":"SPDX","specVersion":"2.3"}', config=cfg)
    assert not wrong_fmt.ok and wrong_fmt.finding is not None
    assert wrong_fmt.finding.rule_id == "PG-DV-003"

    oversized = ingest_cyclonedx_sbom(raw_bom + (" " * 5000), config=cfg)
    assert not oversized.ok and oversized.finding is not None
    assert "max_sbom_bytes" in (oversized.error or "")

    with pytest.raises(CiFeatureDisabledError):
        ingest_cyclonedx_sbom(raw_bom, config=DependencyVettingConfig(enabled=False))


def test_pinned_sha_and_osv_coordinates_only_plus_offline_fallback(tmp_path: Path) -> None:
    sha = "11bd71901bbe5b1630ceea73d27597364c9af683"
    wf = Workflow(
        path=".github/workflows/ci.yml",
        name="CI",
        on="push",
        permissions=None,
        env={"SECRET_ENV": "never-sent-to-osv"},
        jobs=[
            Job(
                id="build",
                name="build",
                runs_on="ubuntu-latest",
                permissions=None,
                env={},
                steps=[
                    Step(name="ok", uses=f"actions/checkout@{sha}", run=None, env={}, line=10),
                    Step(name="bad", uses="actions/setup-python@v5", run=None, env={}, line=12),
                ],
                line=8,
            )
        ],
        expressions=[],
    )
    bom = generate_cyclonedx_sbom(
        [
            SbomComponent(name="pyyaml", version="5.3", ecosystem="PyPI", purl="pkg:pypi/pyyaml@5.3"),
            SbomComponent(name="httpx", version="0.28.1", ecosystem="PyPI", purl="pkg:pypi/httpx@0.28.1"),
        ]
    )

    # 1. Default offline_only=True must make zero HTTP requests
    offline_cache = {
        "pypi:pyyaml@5.3": [{"id": "GHSA-cached-1", "summary": "Offline advisory"}]
    }
    def _fail_if_called(_req: httpx.Request) -> httpx.Response:
        raise AssertionError("Network must not be called when offline_only=True")

    off_cfg = DependencyVettingConfig(enabled=True, osv_enabled=False, offline_only=True)
    off_res = vet_dependencies(
        sbom_input=bom,
        workflow=wf,
        config=off_cfg,
        offline_cache=offline_cache,
        transport=httpx.MockTransport(_fail_if_called),
    )
    assert {f.rule_id for f in off_res.findings} == {"PG-DV-001", "PG-DV-002"}
    assert off_res.used_offline_fallback is True

    # 2. Live OSV enabled: inspect request payload strictly contains coordinates only
    captured_payloads: list[dict[str, object]] = []

    def _osv_ok(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "results": [
                    {"vulns": [{"id": "CVE-2020-14343", "summary": "Arbitrary code execution"}]}
                ]
            },
        )

    live_cfg = DependencyVettingConfig(
        enabled=True,
        osv_enabled=True,
        offline_only=False,
        osv_api_url="https://api.osv.dev/v1/querybatch",
        osv_batch_size=1,
    )
    live_res = vet_dependencies(
        sbom_input=bom,
        workflow=wf,
        config=live_cfg,
        transport=httpx.MockTransport(_osv_ok),
    )
    assert len(captured_payloads) == 2  # batch_size=1 over 2 components
    serialized = json.dumps(captured_payloads)
    assert "never-sent-to-osv" not in serialized
    assert ".github/workflows" not in serialized
    assert any(v.advisory_id == "CVE-2020-14343" for v in live_res.vulnerabilities)

    # 3. 5xx and timeout trigger offline cache fallback cleanly
    cache_file = tmp_path / "osv_cache.json"
    cache_file.write_text(json.dumps(offline_cache), encoding="utf-8")
    fallback_cfg = DependencyVettingConfig(
        enabled=True,
        osv_enabled=True,
        offline_only=False,
        osv_api_url="https://api.osv.dev/v1/querybatch",
        offline_cache_path=str(cache_file),
    )
    for err_status in (400, 429, 502):
        def _err(_req: httpx.Request, code: int = err_status) -> httpx.Response:
            return httpx.Response(code, text="error")

        fb_res = vet_dependencies(
            sbom_input=bom, config=fallback_cfg, transport=httpx.MockTransport(_err)
        )
        assert fb_res.used_offline_fallback is True
        assert fb_res.degraded_reason and "offline cache fallback" in fb_res.degraded_reason
        assert any(v.advisory_id == "GHSA-cached-1" for v in fb_res.vulnerabilities)

    def _timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    to_res = vet_dependencies(
        sbom_input=bom, config=fallback_cfg, transport=httpx.MockTransport(_timeout)
    )
    assert to_res.used_offline_fallback is True
    assert any(v.advisory_id == "GHSA-cached-1" for v in to_res.vulnerabilities)
