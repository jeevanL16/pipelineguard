"""Edge-case tests ensuring >=90% per-module coverage across security/ci."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from security.ci import (
    CiAdaptersConfig,
    CiConfigError,
    CiFeatureDisabledError,
    DependencyVettingConfig,
    PhaseFConfig,
    TelemetryConfig,
    analyze_repository_workflow,
    check_pinned_references,
    ingest_cyclonedx_sbom,
    is_pinned_dependency_reference,
    load_ci_config_file,
    scan_platform_file,
    scan_platform_text,
    validate_ci_config,
    vet_dependencies,
)
from security.ci.vetting import SbomComponent, _parse_purl_coords, extract_workflow_dependency_refs
from security.workflow.models import Job, Workflow


def test_config_validation_edges(tmp_path: Path) -> None:
    with pytest.raises(CiConfigError, match="max_aliases"):
        validate_ci_config(PhaseFConfig(adapters=CiAdaptersConfig(max_aliases=-1)))
    with pytest.raises(CiConfigError, match="max_file_bytes"):
        validate_ci_config(PhaseFConfig(adapters=CiAdaptersConfig(max_file_bytes=10)))
    with pytest.raises(CiConfigError, match="webhook_replay_window_seconds"):
        validate_ci_config(PhaseFConfig(telemetry=TelemetryConfig(webhook_replay_window_seconds=0)))
    with pytest.raises(CiConfigError, match="max_log_bytes"):
        validate_ci_config(PhaseFConfig(telemetry=TelemetryConfig(max_log_bytes=10)))
    with pytest.raises(CiConfigError, match="max_sbom_bytes"):
        validate_ci_config(PhaseFConfig(vetting=DependencyVettingConfig(max_sbom_bytes=10)))
    with pytest.raises(CiConfigError, match="osv_timeout_seconds"):
        validate_ci_config(PhaseFConfig(vetting=DependencyVettingConfig(osv_timeout_seconds=0)))
    with pytest.raises(CiConfigError, match="osv_api_url"):
        validate_ci_config(
            PhaseFConfig(
                vetting=DependencyVettingConfig(enabled=True, osv_enabled=True, offline_only=False)
            )
        )

    bad_yaml = tmp_path / "bad.yml"
    bad_yaml.write_text("dry_run: [unclosed\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="Invalid YAML"):
        load_ci_config_file(bad_yaml)

    bad_sec = tmp_path / "bad_sec.yml"
    bad_sec.write_text("adapters: not_a_dict\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="mapping"):
        load_ci_config_file(bad_sec)

    bad_url_type = tmp_path / "bad_url.yml"
    bad_url_type.write_text("telemetry:\n  github_api_base_url: 123\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="string"):
        load_ci_config_file(bad_url_type)

    bad_env_type = tmp_path / "bad_env.yml"
    bad_env_type.write_text("telemetry:\n  github_token_env: 123\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="strings"):
        load_ci_config_file(bad_env_type)

    bad_osv_type = tmp_path / "bad_osv.yml"
    bad_osv_type.write_text("vetting:\n  osv_api_url: 123\n", encoding="utf-8")
    with pytest.raises(CiConfigError, match="strings"):
        load_ci_config_file(bad_osv_type)


def test_adapter_edge_cases(tmp_path: Path) -> None:
    cfg = CiAdaptersConfig(enabled=True, max_depth=4)
    # Depth overflow triggers YAML limit
    deep = "a:\n  b:\n    c:\n      d:\n        e:\n          f: 1\n"
    res_deep = scan_platform_text("gitlab", deep, ".gitlab-ci.yml", config=cfg)
    assert any(f.rule_id == "PG-GL-090" for f in res_deep.findings)

    # Multi-doc error on single-doc platform + non-dict root
    res_multi = scan_platform_text("gitlab", "a: 1\n---\nb: 2\n", ".gitlab-ci.yml", config=cfg)
    assert any(f.rule_id == "PG-GL-090" for f in res_multi.findings)

    for plat, rid in (("gitlab", "PG-GL-090"), ("circleci", "PG-CC-090")):
        res_list = scan_platform_text(plat, "- just_a_list\n", f"{plat}.yml", config=cfg)
        assert any(f.rule_id == rid for f in res_list.findings)

    # CircleCI non-dict/bad YAML and enabled wrapper
    res_enabled = analyze_repository_workflow(
        "stages: [test]\njob1:\n  image: alpine@sha256:" + ("0" * 64) + "\n  script: ['echo ok']\n",
        ".gitlab-ci.yml",
        platform="gitlab",
        config=PhaseFConfig(adapters=CiAdaptersConfig(enabled=True)),
    )
    assert res_enabled.findings == ()

    # Unsupported platform in config
    with pytest.raises(CiFeatureDisabledError):
        scan_platform_text(
            "tekton", "kind: Task\n", "t.yml", config=CiAdaptersConfig(enabled=True, platforms=("gitlab",))
        )

    # Tekton unsupported kind and TaskRun
    tekton_other = """
apiVersion: v1
kind: ConfigMap
metadata:
  name: ignored
---
apiVersion: tekton.dev/v1
kind: TaskRun
metadata:
  name: tr1
spec:
  taskSpec:
    steps:
      - name: s1
        image: busybox@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
        args: ["echo", "ok"]
"""
    res_tk = scan_platform_text("tekton", tekton_other, "tekton.yaml", config=CiAdaptersConfig(enabled=True))
    assert any(f.rule_id == "PG-TK-090" for f in res_tk.findings)

    # Jenkinsfile clean + scan_platform_file happy path
    jf = tmp_path / "Jenkinsfile"
    jf.write_text(
        "pipeline {\n  agent any\n  stages {\n    stage('Test') {\n      steps {\n        sh 'pytest'\n      }\n    }\n  }\n}\n",
        encoding="utf-8",
    )
    res_jf = scan_platform_file("jenkins", jf, config=CiAdaptersConfig(enabled=True))
    assert res_jf.findings == ()


def test_vetting_edge_cases(tmp_path: Path) -> None:
    assert _parse_purl_coords("not-a-purl") == ("", "", "")
    assert is_pinned_dependency_reference("") is False
    assert is_pinned_dependency_reference("./local-action") is True
    assert is_pinned_dependency_reference("custom/action@v1", allowed_prefixes=("custom/",)) is True
    assert is_pinned_dependency_reference("docker://alpine:latest") is False
    assert is_pinned_dependency_reference("actions/checkout@v4") is False

    cfg_enabled = DependencyVettingConfig(enabled=True)
    for bad_bom in (
        "[]",
        '{"bomFormat":"CycloneDX","specVersion":"1.5","components":{}}',
        '{"bomFormat":"CycloneDX","specVersion":"1.5","components":[{"version":"1.0"}]}',
    ):
        res = ingest_cyclonedx_sbom(bad_bom, config=cfg_enabled)
        assert not res.ok and res.finding is not None

    with pytest.raises(CiFeatureDisabledError):
        check_pinned_references([], file_path="ci.yml", config=DependencyVettingConfig(enabled=False))

    assert (
        check_pinned_references(
            [("actions/checkout@v4", 1, "b")],
            file_path="ci.yml",
            config=DependencyVettingConfig(enabled=True, require_pinned_sha=False),
        )
        == []
    )

    wf = Workflow(
        path="ci.yml",
        name="ci",
        on="push",
        permissions=None,
        env={},
        jobs=[
            Job(
                id="call",
                name="call",
                runs_on=None,
                permissions=None,
                env={},
                steps=[],
                line=5,
                uses="org/repo/.github/workflows/reusable.yml@main",
            )
        ],
        expressions=[],
    )
    assert len(extract_workflow_dependency_refs(wf)) == 1

    with pytest.raises(CiFeatureDisabledError):
        vet_dependencies(config=DependencyVettingConfig(enabled=False))

    # Non-dict offline cache JSON handled cleanly without crash
    bad_cache = tmp_path / "bad_cache.json"
    bad_cache.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    bom = '{"bomFormat":"CycloneDX","specVersion":"1.5","components":[{"name":"pkg","version":"1.0"}]}'
    res_bad_cache = vet_dependencies(
        sbom_input=bom,
        config=DependencyVettingConfig(enabled=True, offline_cache_path=str(bad_cache)),
    )
    assert res_bad_cache.vulnerabilities == ()
    assert isinstance(SbomComponent(name="x", version="1", ecosystem="PyPI"), SbomComponent)
