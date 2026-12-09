"""Multi-platform CI/CD adapters normalizing into PipelineGuard's internal workflow model.

Supported platforms (all disabled by default until CiAdaptersConfig.enabled=True):
- GitLab CI (.gitlab-ci.yml)
- Jenkinsfile (declarative subset via bounded restricted tokenizer; never runs Groovy)
- CircleCI (.circleci/config.yml)
- Tekton (Task, ClusterTask, Pipeline, TaskRun, PipelineRun YAML)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import yaml
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from security.ci.config import CiAdaptersConfig, CiFeatureDisabledError, PhaseFConfig
from security.secrets.protection.redact import redact_secret_text
from security.workflow.analyzer import AnalysisResult, SuppressedFinding, analyze_workflow
from security.workflow.config import Config as WorkflowConfig
from security.workflow.finding import (
    CONFIDENCE_HIGH,
    CONFIDENCE_MEDIUM,
    Finding,
)
from security.workflow.models import Job, ParseResult, Step, Workflow
from security.workflow.parser import WorkflowSafeLoader, parse_workflow_text

_DOCKER_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"@sha256:[0-9a-fA-F]{64}$")
_HEX40_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-fA-F]{40}$")
_CIRCLE_ORB_PINNED_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@\d+\.\d+\.\d+$"
)
_SENSITIVE_VAR_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|ACCESS_KEY|PRIVATE_KEY|AUTH_KEY)",
    re.IGNORECASE,
)
_GITLAB_UNTRUSTED_VAR_RE: Final[re.Pattern[str]] = re.compile(
    r"\$\{?(?:CI_MERGE_REQUEST_TITLE|CI_MERGE_REQUEST_DESCRIPTION|"
    r"CI_COMMIT_MESSAGE|CI_COMMIT_TITLE|CI_COMMIT_TAG|CI_MERGE_REQUEST_SOURCE_BRANCH_NAME)\}?"
)
_CIRCLE_PARAM_EXPR_RE: Final[re.Pattern[str]] = re.compile(
    r"<<\s*(?:pipeline\.(?:git|parameters)|parameters)\.[A-Za-z0-9_.-]{1,100}\s*>>"
)
_TEKTON_PARAM_RE: Final[re.Pattern[str]] = re.compile(r"\$\(params\.[A-Za-z0-9_.-]{1,100}\)")
_JENKINS_GSTRING_UNTRUSTED_RE: Final[re.Pattern[str]] = re.compile(
    r"\$\{(?:params|env\.CHANGE|env\.BRANCH_NAME|CHANGE_TITLE|GIT_BRANCH|"
    r"ghprbPullTitle|gitlabMergeRequestTitle)[A-Za-z0-9_.-]{0,80}\}"
)
_JENKINS_DANGEROUS_CONSTRUCT_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:@Grab\b|\bevaluate\s*\(|\bGroovyShell\b|\bClass\.forName\b|"
    r"\bRuntime\.getRuntime\b|^\s*node\s*(?:\([^)]*\))?\s*\{)",
    re.MULTILINE,
)

# Shared GitHub workflow rules applicable after normalization from non-GitHub CI platforms.
# Excludes GitHub-only permissions/checkout rules that would misclassify GitLab/Jenkins/Circle/Tekton.
_SHARED_NORMALIZED_RULE_PREFIXES: Final[frozenset[str]] = frozenset(
    {
        "PG-WF-008",
        "PG-WF-009",
        "PG-WF-010",
        "PG-WF-011",
        "PG-WF-012",
        "PG-WF-013",
        "PG-WF-014",
        "PG-WF-015",
        "PG-WF-016",
        "PG-WF-017",
        "PG-WF-018",
        "PG-WF-022",
        "PG-WF-023",
    }
)


@dataclass(frozen=True)
class PlatformScanResult:
    """Structured scan output from a Phase F CI/CD platform adapter."""

    platform: str
    parse_result: ParseResult
    findings: tuple[Finding, ...] = field(default_factory=tuple)
    suppressed: tuple[SuppressedFinding, ...] = field(default_factory=tuple)
    unsupported_constructs: tuple[str, ...] = field(default_factory=tuple)


class _BoundedPlatformYamlLoader(WorkflowSafeLoader):
    """YAML SafeLoader enforcing bounded nodes, aliases, depth, and line numbers."""

    max_nodes: int = 5000
    max_aliases: int = 50
    max_depth: int = 32

    def __init__(self, stream: Any) -> None:
        super().__init__(stream)
        self.lines: dict[int, int] = {}
        self.key_lines: dict[int, dict[Any, int]] = {}
        self.unsupported_tags: list[tuple[str, int]] = []
        self.node_count: int = 0
        self.constructed_count: int = 0
        self.alias_count: int = 0
        self.depth: int = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        self.node_count += 1
        if self.node_count > self.max_nodes:
            raise ConstructorError(
                None, None, f"YAML node count exceeds limit of {self.max_nodes}", None
            )
        if self.check_event(yaml.AliasEvent):
            self.alias_count += 1
            if self.alias_count > self.max_aliases:
                raise ConstructorError(
                    None, None, f"YAML alias count exceeds limit of {self.max_aliases}", None
                )
        if self.depth > self.max_depth:
            raise ConstructorError(
                None, None, f"YAML nesting depth exceeds limit of {self.max_depth}", None
            )
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Any, Any]:
        self.flatten_mapping(node)
        self.constructed_count += len(node.value)
        if self.constructed_count > self.max_nodes:
            raise ConstructorError(
                None, None, f"YAML constructed node count exceeds limit of {self.max_nodes}", None
            )
        mapping: dict[Any, Any] = {}
        k_lines: dict[Any, int] = {}
        for k_node, v_node in node.value:
            key = self.construct_object(k_node, deep=deep)
            val = self.construct_object(v_node, deep=deep)
            mapping[key] = val
            k_lines[key] = k_node.start_mark.line + 1
            if isinstance(val, dict):
                self.lines[id(val)] = v_node.start_mark.line + 1
        self.lines[id(mapping)] = node.start_mark.line + 1
        self.key_lines[id(mapping)] = k_lines
        return mapping

    def construct_sequence(self, node: SequenceNode, deep: bool = False) -> list[Any]:
        self.constructed_count += len(node.value)
        if self.constructed_count > self.max_nodes:
            raise ConstructorError(
                None, None, f"YAML constructed node count exceeds limit of {self.max_nodes}", None
            )
        return super().construct_sequence(node, deep=deep)

    def _construct_unknown_tag(self, tag_suffix: str, node: yaml.Node) -> str:
        line = node.start_mark.line + 1
        tag_name = f"!{tag_suffix}"
        self.unsupported_tags.append((tag_name, line))
        if isinstance(node, ScalarNode):
            return f"<unsupported:{tag_name}:{node.value}>"
        return f"<unsupported:{tag_name}>"


_BoundedPlatformYamlLoader.add_multi_constructor(
    "!", _BoundedPlatformYamlLoader._construct_unknown_tag
)


def _make_loader_cls(cfg: CiAdaptersConfig) -> type[_BoundedPlatformYamlLoader]:
    class _ConfiguredLoader(_BoundedPlatformYamlLoader):
        max_nodes = cfg.max_nodes
        max_aliases = cfg.max_aliases
        max_depth = cfg.max_depth

    return _ConfiguredLoader


def _safe_load_bounded_yaml_docs(
    text: str,
    cfg: CiAdaptersConfig,
    *,
    allow_multi_doc: bool = False,
) -> tuple[list[Any], dict[int, int], dict[int, dict[Any, int]], list[tuple[str, int]], str | None]:
    raw_bytes = text.encode("utf-8", errors="surrogateescape")
    if len(raw_bytes) > cfg.max_file_bytes:
        return (
            [],
            {},
            {},
            [],
            f"Input exceeds max_file_bytes limit ({len(raw_bytes)} > {cfg.max_file_bytes})",
        )
    loader_cls = _make_loader_cls(cfg)
    loader = loader_cls(text)
    docs: list[Any] = []
    try:
        while loader.check_data():  # type: ignore[no-untyped-call]
            docs.append(loader.get_data())
            if not allow_multi_doc and len(docs) > 1:
                return (
                    [],
                    {},
                    {},
                    list(loader.unsupported_tags),
                    "Unexpected multiple YAML documents in single-document CI file",
                )
    except (yaml.YAMLError, RecursionError) as exc:
        return [], {}, {}, list(loader.unsupported_tags), f"YAML parse/limit error: {exc}"
    finally:
        loader.dispose()
    return docs, loader.lines, loader.key_lines, loader.unsupported_tags, None


def _is_image_pinned(image: str) -> bool:
    cleaned = image.strip()
    if not cleaned:
        return False
    if _DOCKER_DIGEST_RE.search(cleaned):
        return True
    return False


def _is_literal_secret_candidate(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    s = value.strip()
    if len(s) < 6:
        return False
    if s.startswith(("$", "${", "$(", "<<")) or "credentials(" in s.lower():
        return False
    return s.lower() not in {"changeme", "placeholder", "example", "dummy", "none", "null"}


def _safe_secret_var_snippet(key: str) -> str:
    return redact_secret_text(f"{key}=<REDACTED>")


def _run_shared_detectors(parse_result: ParseResult) -> AnalysisResult:
    shared_res = analyze_workflow(parse_result, WorkflowConfig())
    kept = tuple(
        f for f in shared_res.findings if f.rule_id in _SHARED_NORMALIZED_RULE_PREFIXES
    )
    return AnalysisResult(
        findings=kept,
        suppressed=shared_res.suppressed,
        workflows_analyzed=shared_res.workflows_analyzed,
    )


def _merge_sorted(
    platform_findings: list[Finding],
    shared_res: AnalysisResult,
) -> tuple[Finding, ...]:
    seen: set[str] = set()
    merged: list[Finding] = []
    for item in [*platform_findings, *shared_res.findings]:
        fp = item.fingerprint()
        if fp not in seen:
            seen.add(fp)
            merged.append(item)
    merged.sort(key=lambda f: (f.sort_key(), f.fingerprint()))
    return tuple(merged)


# ---------------------------------------------------------------------------
# GitLab CI adapter
# ---------------------------------------------------------------------------

_GITLAB_RESERVED_KEYS: Final[frozenset[str]] = frozenset(
    {
        "stages",
        "variables",
        "default",
        "workflow",
        "include",
        "image",
        "services",
        "before_script",
        "after_script",
        "cache",
        "pages",
    }
)


def _extract_gitlab_image(val: Any) -> str | None:
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict) and isinstance(val.get("name"), str):
        return str(val["name"]).strip()
    return None


def _gitlab_script_text(val: Any) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return "\n".join(str(line) for line in val if isinstance(line, (str, int, float)))
    return ""


def _scan_gitlab(text: str, file_path: str, cfg: CiAdaptersConfig) -> PlatformScanResult:
    docs, lines, key_lines, unsupported_tags, err = _safe_load_bounded_yaml_docs(
        text, cfg, allow_multi_doc=False
    )
    findings: list[Finding] = []
    unsupported: list[str] = []

    if err is not None:
        findings.append(
            Finding(
                rule_id="PG-GL-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=err,
                confidence=CONFIDENCE_HIGH,
            )
        )
        pr = ParseResult(workflow=None, error=err, raw_text=text, path=file_path)
        return PlatformScanResult(
            platform="gitlab",
            parse_result=pr,
            findings=tuple(findings),
            unsupported_constructs=(err,),
        )

    data = docs[0] if docs else {}
    if not isinstance(data, dict):
        msg = "GitLab CI config root must be a YAML mapping"
        findings.append(
            Finding(
                rule_id="PG-GL-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=msg,
                confidence=CONFIDENCE_HIGH,
            )
        )
        return PlatformScanResult(
            platform="gitlab",
            parse_result=ParseResult(workflow=None, error=msg, raw_text=text, path=file_path),
            findings=tuple(findings),
            unsupported_constructs=(msg,),
        )

    for tag_name, tag_line in unsupported_tags:
        desc = f"Unsupported GitLab YAML tag {tag_name}"
        unsupported.append(desc)
        if cfg.flag_unsupported_constructs:
            findings.append(
                Finding(
                    rule_id="PG-GL-090",
                    file=file_path,
                    line=tag_line,
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet=tag_name,
                    message=desc,
                    confidence=CONFIDENCE_MEDIUM,
                )
            )

    root_klines = key_lines.get(id(data), {})
    raw_global_vars = data.get("variables")
    global_vars: dict[Any, Any] = raw_global_vars if isinstance(raw_global_vars, dict) else {}
    global_env: dict[str, Any] = {str(k): v for k, v in global_vars.items()}
    if str(global_env.get("DOCKER_TLS_CERTDIR", "unset")) == "":
        findings.append(
            Finding(
                rule_id="PG-GL-002",
                file=file_path,
                line=root_klines.get("variables"),
                column=None,
                job_id=None,
                step_name=None,
                snippet='DOCKER_TLS_CERTDIR: ""',
                message="GitLab CI disables Docker TLS verification via empty DOCKER_TLS_CERTDIR",
                confidence=CONFIDENCE_HIGH,
            )
        )

    for var_name, var_val in global_env.items():
        if isinstance(var_name, str) and _SENSITIVE_VAR_RE.search(var_name):
            if _is_literal_secret_candidate(var_val):
                findings.append(
                    Finding(
                        rule_id="PG-GL-003",
                        file=file_path,
                        line=key_lines.get(id(global_vars), {}).get(var_name),
                        column=None,
                        job_id=None,
                        step_name=None,
                        snippet=_safe_secret_var_snippet(var_name),
                        message=f"Potential credential literal assigned to CI variable '{var_name}'",
                        confidence=CONFIDENCE_HIGH,
                    )
                )

    include_val = data.get("include")
    if include_val is not None:
        inc_items = include_val if isinstance(include_val, list) else [include_val]
        for item in inc_items:
            if isinstance(item, dict) and "remote" in item and cfg.flag_unsupported_constructs:
                desc = f"Remote GitLab include cannot be verified statically: {item.get('remote')}"
                unsupported.append(desc)
                findings.append(
                    Finding(
                        rule_id="PG-GL-090",
                        file=file_path,
                        line=root_klines.get("include"),
                        column=None,
                        job_id=None,
                        step_name=None,
                        snippet="include: remote",
                        message=desc,
                        confidence=CONFIDENCE_MEDIUM,
                    )
                )

    top_img = _extract_gitlab_image(data.get("image"))
    if top_img and not _is_image_pinned(top_img):
        findings.append(
            Finding(
                rule_id="PG-GL-001",
                file=file_path,
                line=root_klines.get("image"),
                column=None,
                job_id=None,
                step_name=None,
                snippet=f"image: {top_img}",
                message=f"GitLab default container image '{top_img}' is not pinned by @sha256 digest",
                confidence=CONFIDENCE_HIGH,
            )
        )

    jobs: list[Job] = []
    for key, val in data.items():
        if not isinstance(key, str) or key.startswith(".") or key in _GITLAB_RESERVED_KEYS:
            continue
        if not isinstance(val, dict):
            continue
        j_line = root_klines.get(key) or lines.get(id(val))
        j_klines = key_lines.get(id(val), {})
        j_img = _extract_gitlab_image(val.get("image"))
        if j_img and not _is_image_pinned(j_img):
            findings.append(
                Finding(
                    rule_id="PG-GL-001",
                    file=file_path,
                    line=j_klines.get("image", j_line),
                    column=None,
                    job_id=key,
                    step_name=None,
                    snippet=f"image: {j_img}",
                    message=f"Job '{key}' container image '{j_img}' lacks immutable @sha256 digest",
                    confidence=CONFIDENCE_HIGH,
                )
            )
        services = val.get("services")
        if isinstance(services, list):
            for svc in services:
                svc_name = _extract_gitlab_image(svc) or ""
                svc_priv = isinstance(svc, dict) and bool(svc.get("privileged"))
                if "dind" in svc_name.lower() or svc_priv:
                    findings.append(
                        Finding(
                            rule_id="PG-GL-002",
                            file=file_path,
                            line=j_klines.get("services", j_line),
                            column=None,
                            job_id=key,
                            step_name=None,
                            snippet=f"services: {svc_name or 'privileged'}",
                            message=f"Job '{key}' enables privileged / Docker-in-Docker service",
                            confidence=CONFIDENCE_HIGH,
                        )
                    )

        raw_j_vars = val.get("variables")
        j_vars: dict[Any, Any] = raw_j_vars if isinstance(raw_j_vars, dict) else {}
        j_env: dict[str, Any] = {str(k): v for k, v in j_vars.items()}
        for v_k, v_v in j_vars.items():
            if isinstance(v_k, str) and _SENSITIVE_VAR_RE.search(v_k) and _is_literal_secret_candidate(v_v):
                findings.append(
                    Finding(
                        rule_id="PG-GL-003",
                        file=file_path,
                        line=key_lines.get(id(j_vars), {}).get(v_k, j_line),
                        column=None,
                        job_id=key,
                        step_name=None,
                        snippet=_safe_secret_var_snippet(v_k),
                        message=f"Job '{key}' assigns literal secret candidate to '{v_k}'",
                        confidence=CONFIDENCE_HIGH,
                    )
                )

        rules_raw = val.get("rules")
        if isinstance(rules_raw, list):
            for rule_item in rules_raw:
                if isinstance(rule_item, dict) and "merge_request_event" in str(rule_item.get("if", "")):
                    findings.append(
                        Finding(
                            rule_id="PG-GL-004",
                            file=file_path,
                            line=j_klines.get("rules", j_line),
                            column=None,
                            job_id=key,
                            step_name=None,
                            snippet=str(rule_item.get("if", "")),
                            message=f"Job '{key}' executes on untrusted merge_request_event trigger",
                            confidence=CONFIDENCE_MEDIUM,
                        )
                    )

        steps: list[Step] = []
        for s_key in ("before_script", "script", "after_script"):
            script_str = _gitlab_script_text(val.get(s_key))
            if not script_str:
                continue
            s_line = j_klines.get(s_key, j_line)
            if _GITLAB_UNTRUSTED_VAR_RE.search(script_str):
                findings.append(
                    Finding(
                        rule_id="PG-GL-005",
                        file=file_path,
                        line=s_line,
                        column=None,
                        job_id=key,
                        step_name=s_key,
                        snippet=script_str[:160],
                        message=f"Job '{key}' ({s_key}) interpolates untrusted GitLab MR/commit variable",
                        confidence=CONFIDENCE_HIGH,
                    )
                )
            steps.append(
                Step(
                    name=s_key,
                    uses=f"docker://{j_img}" if j_img else None,
                    run=script_str,
                    env=j_env,
                    line=s_line,
                )
            )
        jobs.append(
            Job(
                id=key,
                name=key,
                runs_on=j_img or top_img,
                permissions=None,
                env=j_env,
                steps=steps,
                line=j_line,
            )
        )

    raw_wf_block = data.get("workflow")
    wf_name = (
        str(raw_wf_block.get("name"))
        if isinstance(raw_wf_block, dict) and raw_wf_block.get("name") is not None
        else None
    )
    wf = Workflow(
        path=file_path,
        name=wf_name,
        on=raw_wf_block,
        permissions=None,
        env=global_env,
        jobs=jobs,
        expressions=[],
        line=1,
    )
    pr = ParseResult(workflow=wf, error=None, raw_text=text, path=file_path)
    shared = _run_shared_detectors(pr)
    return PlatformScanResult(
        platform="gitlab",
        parse_result=pr,
        findings=_merge_sorted(findings, shared),
        suppressed=tuple(shared.suppressed),
        unsupported_constructs=tuple(unsupported),
    )


# ---------------------------------------------------------------------------
# Jenkinsfile declarative-only restricted tokenizer adapter (never runs Groovy)
# ---------------------------------------------------------------------------

_JENKINS_SUPPORTED_TOP: Final[frozenset[str]] = frozenset(
    {"agent", "environment", "triggers", "options", "parameters", "tools", "stages", "post"}
)
_STRING_LIT_RE: Final[re.Pattern[str]] = re.compile(
    r'"""([\s\S]*?)"""|\'\'\'([\s\S]*?)\'\'\'|"([^"\n]*)"|\'([^\'\n]*)\''
)


def _strip_groovy_comments(text: str) -> str:
    # Preserve newlines for accurate 1-based line calculation.
    out: list[str] = []
    i = 0
    n = len(text)
    in_quote: str | None = None
    while i < n:
        ch = text[i]
        if in_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _find_matching_brace(text: str, open_idx: int) -> int | None:
    depth = 0
    in_quote: str | None = None
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
        else:
            if ch in ('"', "'"):
                in_quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return None


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _scan_jenkins(text: str, file_path: str, cfg: CiAdaptersConfig) -> PlatformScanResult:
    findings: list[Finding] = []
    unsupported: list[str] = []
    raw_bytes = text.encode("utf-8", errors="surrogateescape")
    if len(raw_bytes) > cfg.max_file_bytes:
        msg = f"Jenkinsfile exceeds max_file_bytes ({len(raw_bytes)} > {cfg.max_file_bytes})"
        findings.append(
            Finding(
                rule_id="PG-JK-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=msg,
                confidence=CONFIDENCE_HIGH,
            )
        )
        pr = ParseResult(workflow=None, error=msg, raw_text=text, path=file_path)
        return PlatformScanResult(
            platform="jenkins",
            parse_result=pr,
            findings=tuple(findings),
            unsupported_constructs=(msg,),
        )

    cleaned = _strip_groovy_comments(text)
    for m_danger in _JENKINS_DANGEROUS_CONSTRUCT_RE.finditer(cleaned):
        lno = _line_of(cleaned, m_danger.start())
        msg = f"Non-declarative or arbitrary Groovy construct detected: {m_danger.group(0).strip()!r}"
        unsupported.append(msg)
        findings.append(
            Finding(
                rule_id="PG-JK-001",
                file=file_path,
                line=lno,
                column=None,
                job_id=None,
                step_name=None,
                snippet=m_danger.group(0).strip(),
                message=msg,
                confidence=CONFIDENCE_HIGH,
            )
        )

    pipe_m = re.search(r"\bpipeline\s*\{", cleaned)
    if pipe_m is None:
        if not findings:
            msg = "Missing declarative 'pipeline { ... }' root block"
            unsupported.append(msg)
            findings.append(
                Finding(
                    rule_id="PG-JK-090",
                    file=file_path,
                    line=1,
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet="",
                    message=msg,
                    confidence=CONFIDENCE_HIGH,
                )
            )
        pr = ParseResult(workflow=None, error="Missing declarative pipeline root", raw_text=text, path=file_path)
        return PlatformScanResult(
            platform="jenkins",
            parse_result=pr,
            findings=tuple(findings),
            unsupported_constructs=tuple(unsupported),
        )

    brace_start = cleaned.find("{", pipe_m.start())
    brace_end = _find_matching_brace(cleaned, brace_start)
    if brace_end is None:
        msg = "Unclosed brace in declarative pipeline block"
        unsupported.append(msg)
        findings.append(
            Finding(
                rule_id="PG-JK-090",
                file=file_path,
                line=_line_of(cleaned, brace_start),
                column=None,
                job_id=None,
                step_name=None,
                snippet="pipeline {",
                message=msg,
                confidence=CONFIDENCE_HIGH,
            )
        )
        pr = ParseResult(workflow=None, error=msg, raw_text=text, path=file_path)
        return PlatformScanResult(
            platform="jenkins",
            parse_result=pr,
            findings=tuple(findings),
            unsupported_constructs=tuple(unsupported),
        )

    body = cleaned[brace_start + 1 : brace_end]
    # Check global environment block
    env_m = re.search(r"\benvironment\s*\{", body)
    global_env: dict[str, Any] = {}
    if env_m is not None:
        eb_start = body.find("{", env_m.start())
        eb_end = _find_matching_brace(body, eb_start)
        if eb_end is not None:
            env_body = body[eb_start + 1 : eb_end]
            for assign in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^\n]+)", env_body):
                k, raw_v = assign.group(1), assign.group(2).strip().strip("'\"")
                global_env[k] = raw_v
                if _SENSITIVE_VAR_RE.search(k) and _is_literal_secret_candidate(raw_v):
                    findings.append(
                        Finding(
                            rule_id="PG-JK-002",
                            file=file_path,
                            line=_line_of(cleaned, brace_start + 1 + eb_start + assign.start()),
                            column=None,
                            job_id=None,
                            step_name=None,
                            snippet=_safe_secret_var_snippet(k),
                            message=f"Literal secret assigned to Jenkins environment variable '{k}'",
                            confidence=CONFIDENCE_HIGH,
                        )
                    )

    # Check triggers block
    trig_m = re.search(r"\btriggers\s*\{", body)
    if trig_m is not None:
        tb_start = body.find("{", trig_m.start())
        tb_end = _find_matching_brace(body, tb_start)
        if tb_end is not None:
            trig_body = body[tb_start + 1 : tb_end]
            if re.search(r"\b(?:GenericTrigger|githubPullRequest|pullRequest)\b", trig_body):
                findings.append(
                    Finding(
                        rule_id="PG-JK-005",
                        file=file_path,
                        line=_line_of(cleaned, brace_start + 1 + trig_m.start()),
                        column=None,
                        job_id=None,
                        step_name=None,
                        snippet=trig_body.strip()[:120],
                        message="Jenkinsfile configures generic/PR webhook trigger requiring auth verification",
                        confidence=CONFIDENCE_MEDIUM,
                    )
                )

    # Check docker image directives
    for img_m in re.finditer(r"\bimage\s+(['\"])([^'\"]+)\1", body):
        img_ref = img_m.group(2)
        if not _is_image_pinned(img_ref):
            findings.append(
                Finding(
                    rule_id="PG-JK-003",
                    file=file_path,
                    line=_line_of(cleaned, brace_start + 1 + img_m.start()),
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet=f"image '{img_ref}'",
                    message=f"Jenkins agent docker image '{img_ref}' lacks immutable @sha256 digest",
                    confidence=CONFIDENCE_HIGH,
                )
            )

    # Flag unsupported top-level directives inside pipeline { ... }
    pos = 0
    while pos < len(body):
        m_dir = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\{", body[pos:])
        if m_dir is None:
            break
        dir_name = m_dir.group(1)
        abs_open = pos + m_dir.start() + m_dir.group(0).rfind("{")
        abs_close = _find_matching_brace(body, abs_open)
        if dir_name not in _JENKINS_SUPPORTED_TOP:
            desc = f"Unsupported declarative Jenkinsfile directive '{dir_name}'"
            unsupported.append(desc)
            if cfg.flag_unsupported_constructs:
                findings.append(
                    Finding(
                        rule_id="PG-JK-090",
                        file=file_path,
                        line=_line_of(cleaned, brace_start + 1 + pos + m_dir.start()),
                        column=None,
                        job_id=None,
                        step_name=None,
                        snippet=f"{dir_name} {{ ... }}",
                        message=desc,
                        confidence=CONFIDENCE_MEDIUM,
                    )
                )
        pos = (abs_close + 1) if abs_close is not None else (abs_open + 1)

    # Extract stages -> steps
    jobs: list[Job] = []
    stages_m = re.search(r"\bstages\s*\{", body)
    if stages_m is not None:
        st_open = body.find("{", stages_m.start())
        st_close = _find_matching_brace(body, st_open)
        if st_close is not None:
            stages_body = body[st_open + 1 : st_close]
            s_pos = 0
            while s_pos < len(stages_body):
                st_item = re.search(
                    r"\bstage\s*\(\s*(['\"])([^'\"]+)\1\s*\)\s*\{",
                    stages_body[s_pos:],
                )
                if st_item is None:
                    break
                stage_name = st_item.group(2)
                inner_open = s_pos + st_item.end() - 1
                inner_close = _find_matching_brace(stages_body, inner_open)
                if inner_close is None:
                    break
                stage_block = stages_body[inner_open + 1 : inner_close]
                stage_abs_offset = brace_start + 1 + st_open + 1 + inner_open + 1
                stage_line = _line_of(cleaned, stage_abs_offset)

                if re.search(r"\bscript\s*\{", stage_block) and cfg.flag_unsupported_constructs:
                    desc = f"Stage '{stage_name}' uses Groovy 'script {{ ... }}' escape hatch"
                    unsupported.append(desc)
                    findings.append(
                        Finding(
                            rule_id="PG-JK-001",
                            file=file_path,
                            line=stage_line,
                            column=None,
                            job_id=stage_name,
                            step_name="script",
                            snippet="script { ... }",
                            message=desc,
                            confidence=CONFIDENCE_HIGH,
                        )
                    )

                steps: list[Step] = []
                for cmd_m in re.finditer(
                    r'\b(sh|bat)\s+(?:"""([\s\S]*?)"""|\'\'\'([\s\S]*?)\'\'\'|"([^"\n]*)"|\'([^\'\n]*)\')',
                    stage_block,
                ):
                    cmd_type = cmd_m.group(1)
                    double_q = cmd_m.group(2) or cmd_m.group(4)
                    single_q = cmd_m.group(3) or cmd_m.group(5)
                    script_txt = double_q if double_q is not None else (single_q or "")
                    cmd_line = _line_of(cleaned, stage_abs_offset + cmd_m.start())
                    if double_q is not None and _JENKINS_GSTRING_UNTRUSTED_RE.search(double_q):
                        findings.append(
                            Finding(
                                rule_id="PG-JK-004",
                                file=file_path,
                                line=cmd_line,
                                column=None,
                                job_id=stage_name,
                                step_name=cmd_type,
                                snippet=script_txt[:160],
                                message=f"Stage '{stage_name}' uses double-quoted Jenkins GString interpolation",
                                confidence=CONFIDENCE_HIGH,
                            )
                        )
                    steps.append(
                        Step(
                            name=cmd_type,
                            uses=None,
                            run=script_txt,
                            env=dict(global_env),
                            line=cmd_line,
                        )
                    )
                jobs.append(
                    Job(
                        id=stage_name,
                        name=stage_name,
                        runs_on="jenkins",
                        permissions=None,
                        env=dict(global_env),
                        steps=steps,
                        line=stage_line,
                    )
                )
                s_pos = inner_close + 1

    wf = Workflow(
        path=file_path,
        name=file_path,
        on="jenkins",
        permissions=None,
        env=global_env,
        jobs=jobs,
        expressions=[],
        line=1,
    )
    pr = ParseResult(workflow=wf, error=None, raw_text=text, path=file_path)
    shared = _run_shared_detectors(pr)
    return PlatformScanResult(
        platform="jenkins",
        parse_result=pr,
        findings=_merge_sorted(findings, shared),
        suppressed=tuple(shared.suppressed),
        unsupported_constructs=tuple(unsupported),
    )


# ---------------------------------------------------------------------------
# CircleCI adapter
# ---------------------------------------------------------------------------


def _scan_circleci(text: str, file_path: str, cfg: CiAdaptersConfig) -> PlatformScanResult:
    docs, lines, key_lines, unsupported_tags, err = _safe_load_bounded_yaml_docs(
        text, cfg, allow_multi_doc=False
    )
    findings: list[Finding] = []
    unsupported: list[str] = []

    if err is not None:
        findings.append(
            Finding(
                rule_id="PG-CC-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=err,
                confidence=CONFIDENCE_HIGH,
            )
        )
        return PlatformScanResult(
            platform="circleci",
            parse_result=ParseResult(workflow=None, error=err, raw_text=text, path=file_path),
            findings=tuple(findings),
            unsupported_constructs=(err,),
        )

    data = docs[0] if docs else {}
    if not isinstance(data, dict):
        msg = "CircleCI config root must be a YAML mapping"
        findings.append(
            Finding(
                rule_id="PG-CC-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=msg,
                confidence=CONFIDENCE_HIGH,
            )
        )
        return PlatformScanResult(
            platform="circleci",
            parse_result=ParseResult(workflow=None, error=msg, raw_text=text, path=file_path),
            findings=tuple(findings),
            unsupported_constructs=(msg,),
        )

    for tag_name, tag_line in unsupported_tags:
        desc = f"Unsupported CircleCI YAML tag {tag_name}"
        unsupported.append(desc)
        if cfg.flag_unsupported_constructs:
            findings.append(
                Finding(
                    rule_id="PG-CC-090",
                    file=file_path,
                    line=tag_line,
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet=tag_name,
                    message=desc,
                    confidence=CONFIDENCE_MEDIUM,
                )
            )

    root_klines = key_lines.get(id(data), {})
    raw_orbs = data.get("orbs")
    orbs: dict[Any, Any] = raw_orbs if isinstance(raw_orbs, dict) else {}
    for orb_alias, orb_ref in orbs.items():
        if isinstance(orb_ref, str) and not _CIRCLE_ORB_PINNED_RE.match(orb_ref.strip()):
            findings.append(
                Finding(
                    rule_id="PG-CC-001",
                    file=file_path,
                    line=key_lines.get(id(orbs), {}).get(orb_alias, root_klines.get("orbs")),
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet=f"{orb_alias}: {orb_ref}",
                    message=f"CircleCI orb '{orb_alias}' uses mutable version '{orb_ref}'",
                    confidence=CONFIDENCE_HIGH,
                )
            )

    if data.get("setup") is True and cfg.flag_unsupported_constructs:
        desc = "CircleCI dynamic config setup: true generates downstream workflows dynamically"
        unsupported.append(desc)
        findings.append(
            Finding(
                rule_id="PG-CC-090",
                file=file_path,
                line=root_klines.get("setup"),
                column=None,
                job_id=None,
                step_name=None,
                snippet="setup: true",
                message=desc,
                confidence=CONFIDENCE_MEDIUM,
            )
        )

    raw_wf_map = data.get("workflows")
    workflows_map: dict[Any, Any] = raw_wf_map if isinstance(raw_wf_map, dict) else {}
    for wf_name, wf_body in workflows_map.items():
        if wf_name == "version" or not isinstance(wf_body, dict):
            continue
        wf_jobs = wf_body.get("jobs")
        if isinstance(wf_jobs, list):
            for entry in wf_jobs:
                if isinstance(entry, dict):
                    for jn, jcfg in entry.items():
                        if isinstance(jcfg, dict) and jcfg.get("context"):
                            raw_filters = jcfg.get("filters")
                            filters: dict[Any, Any] = (
                                raw_filters if isinstance(raw_filters, dict) else {}
                            )
                            raw_branches = filters.get("branches")
                            branches: dict[Any, Any] = (
                                raw_branches if isinstance(raw_branches, dict) else {}
                            )
                            if not branches.get("only"):
                                findings.append(
                                    Finding(
                                        rule_id="PG-CC-005",
                                        file=file_path,
                                        line=key_lines.get(id(jcfg), {}).get("context"),
                                        column=None,
                                        job_id=str(jn),
                                        step_name=None,
                                        snippet=f"context: {jcfg.get('context')}",
                                        message=f"Workflow job '{jn}' grants secret context without branches.only filter",
                                        confidence=CONFIDENCE_HIGH,
                                    )
                                )

    raw_jobs_map = data.get("jobs")
    jobs_map: dict[Any, Any] = raw_jobs_map if isinstance(raw_jobs_map, dict) else {}
    jobs: list[Job] = []
    for job_name, job_body in jobs_map.items():
        if not isinstance(job_body, dict):
            continue
        j_line = key_lines.get(id(jobs_map), {}).get(job_name) or lines.get(id(job_body))
        j_klines = key_lines.get(id(job_body), {})
        raw_j_env = job_body.get("environment")
        j_env_map: dict[Any, Any] = raw_j_env if isinstance(raw_j_env, dict) else {}
        j_env: dict[str, Any] = {str(k): v for k, v in j_env_map.items()}
        for ek, ev in j_env_map.items():
            if isinstance(ek, str) and _SENSITIVE_VAR_RE.search(ek) and _is_literal_secret_candidate(ev):
                findings.append(
                    Finding(
                        rule_id="PG-CC-002",
                        file=file_path,
                        line=key_lines.get(id(j_env), {}).get(ek, j_line),
                        column=None,
                        job_id=str(job_name),
                        step_name=None,
                        snippet=_safe_secret_var_snippet(ek),
                        message=f"Job '{job_name}' assigns literal credential to environment '{ek}'",
                        confidence=CONFIDENCE_HIGH,
                    )
                )

        docker_list = job_body.get("docker")
        primary_img: str | None = None
        if isinstance(docker_list, list):
            for d_item in docker_list:
                if isinstance(d_item, dict) and isinstance(d_item.get("image"), str):
                    img = str(d_item["image"]).strip()
                    primary_img = primary_img or img
                    if not _is_image_pinned(img):
                        findings.append(
                            Finding(
                                rule_id="PG-CC-001",
                                file=file_path,
                                line=key_lines.get(id(d_item), {}).get("image", j_line),
                                column=None,
                                job_id=str(job_name),
                                step_name=None,
                                snippet=f"image: {img}",
                                message=f"Job '{job_name}' docker image '{img}' lacks @sha256 digest",
                                confidence=CONFIDENCE_HIGH,
                            )
                        )
        if "machine" in job_body:
            findings.append(
                Finding(
                    rule_id="PG-CC-003",
                    file=file_path,
                    line=j_klines.get("machine", j_line),
                    column=None,
                    job_id=str(job_name),
                    step_name=None,
                    snippet="machine: ...",
                    message=f"Job '{job_name}' uses privileged machine VM executor",
                    confidence=CONFIDENCE_MEDIUM,
                )
            )

        steps: list[Step] = []
        raw_steps = job_body.get("steps")
        if isinstance(raw_steps, list):
            for step_item in raw_steps:
                if isinstance(step_item, dict):
                    if "setup_remote_docker" in step_item:
                        findings.append(
                            Finding(
                                rule_id="PG-CC-003",
                                file=file_path,
                                line=key_lines.get(id(step_item), {}).get("setup_remote_docker", j_line),
                                column=None,
                                job_id=str(job_name),
                                step_name="setup_remote_docker",
                                snippet="setup_remote_docker",
                                message=f"Job '{job_name}' enables setup_remote_docker",
                                confidence=CONFIDENCE_MEDIUM,
                            )
                        )
                    elif "run" in step_item:
                        run_val = step_item["run"]
                        cmd = (
                            run_val
                            if isinstance(run_val, str)
                            else (
                                str(run_val.get("command", ""))
                                if isinstance(run_val, dict)
                                else ""
                            )
                        )
                        s_name = (
                            str(run_val.get("name"))
                            if isinstance(run_val, dict) and run_val.get("name")
                            else "run"
                        )
                        s_line = key_lines.get(id(step_item), {}).get("run", j_line)
                        if _CIRCLE_PARAM_EXPR_RE.search(cmd):
                            findings.append(
                                Finding(
                                    rule_id="PG-CC-004",
                                    file=file_path,
                                    line=s_line,
                                    column=None,
                                    job_id=str(job_name),
                                    step_name=s_name,
                                    snippet=cmd[:160],
                                    message=f"Job '{job_name}' interpolates CircleCI pipeline parameter in shell run",
                                    confidence=CONFIDENCE_HIGH,
                                )
                            )
                        steps.append(
                            Step(
                                name=s_name,
                                uses=f"docker://{primary_img}" if primary_img else None,
                                run=cmd,
                                env=j_env,
                                line=s_line,
                            )
                        )
        jobs.append(
            Job(
                id=str(job_name),
                name=str(job_name),
                runs_on=primary_img or "circleci",
                permissions=None,
                env=j_env,
                steps=steps,
                line=j_line,
            )
        )

    wf = Workflow(
        path=file_path,
        name=file_path,
        on=workflows_map,
        permissions=None,
        env={},
        jobs=jobs,
        expressions=[],
        line=1,
    )
    pr = ParseResult(workflow=wf, error=None, raw_text=text, path=file_path)
    shared = _run_shared_detectors(pr)
    return PlatformScanResult(
        platform="circleci",
        parse_result=pr,
        findings=_merge_sorted(findings, shared),
        suppressed=tuple(shared.suppressed),
        unsupported_constructs=tuple(unsupported),
    )


# ---------------------------------------------------------------------------
# Tekton adapter
# ---------------------------------------------------------------------------

_TEKTON_KINDS: Final[frozenset[str]] = frozenset(
    {"Task", "ClusterTask", "Pipeline", "TaskRun", "PipelineRun"}
)


def _scan_tekton(text: str, file_path: str, cfg: CiAdaptersConfig) -> PlatformScanResult:
    docs, lines, key_lines, unsupported_tags, err = _safe_load_bounded_yaml_docs(
        text, cfg, allow_multi_doc=True
    )
    findings: list[Finding] = []
    unsupported: list[str] = []

    if err is not None:
        findings.append(
            Finding(
                rule_id="PG-TK-090",
                file=file_path,
                line=1,
                column=None,
                job_id=None,
                step_name=None,
                snippet="",
                message=err,
                confidence=CONFIDENCE_HIGH,
            )
        )
        return PlatformScanResult(
            platform="tekton",
            parse_result=ParseResult(workflow=None, error=err, raw_text=text, path=file_path),
            findings=tuple(findings),
            unsupported_constructs=(err,),
        )

    for tag_name, tag_line in unsupported_tags:
        desc = f"Unsupported Tekton YAML tag {tag_name}"
        unsupported.append(desc)
        if cfg.flag_unsupported_constructs:
            findings.append(
                Finding(
                    rule_id="PG-TK-090",
                    file=file_path,
                    line=tag_line,
                    column=None,
                    job_id=None,
                    step_name=None,
                    snippet=tag_name,
                    message=desc,
                    confidence=CONFIDENCE_MEDIUM,
                )
            )

    jobs: list[Job] = []
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        kind = str(doc.get("kind", ""))
        api_version = str(doc.get("apiVersion", ""))
        if not api_version.startswith("tekton.dev/") or kind not in _TEKTON_KINDS:
            desc = f"Unsupported Tekton resource kind={kind!r}, apiVersion={api_version!r}"
            unsupported.append(desc)
            if cfg.flag_unsupported_constructs:
                findings.append(
                    Finding(
                        rule_id="PG-TK-090",
                        file=file_path,
                        line=lines.get(id(doc), 1),
                        column=None,
                        job_id=None,
                        step_name=None,
                        snippet=f"kind: {kind}",
                        message=desc,
                        confidence=CONFIDENCE_MEDIUM,
                    )
                )
            continue

        raw_meta = doc.get("metadata")
        meta: dict[Any, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        res_name = str(meta.get("name") or kind.lower())
        raw_spec = doc.get("spec")
        spec: dict[Any, Any] = raw_spec if isinstance(raw_spec, dict) else {}
        spec_klines = key_lines.get(id(spec), {})

        volumes = spec.get("volumes")
        if isinstance(volumes, list):
            for vol in volumes:
                if isinstance(vol, dict) and "hostPath" in vol:
                    findings.append(
                        Finding(
                            rule_id="PG-TK-002",
                            file=file_path,
                            line=key_lines.get(id(vol), {}).get("hostPath", spec_klines.get("volumes")),
                            column=None,
                            job_id=res_name,
                            step_name=None,
                            snippet="hostPath volume mount",
                            message=f"Tekton resource '{res_name}' mounts hostPath volume",
                            confidence=CONFIDENCE_HIGH,
                        )
                    )

        tasks_to_inspect: list[tuple[str, dict[str, Any]]] = []
        if kind in {"Task", "ClusterTask"}:
            tasks_to_inspect.append((res_name, spec))
        elif kind == "TaskRun":
            task_spec = spec.get("taskSpec")
            if isinstance(task_spec, dict):
                tasks_to_inspect.append((res_name, task_spec))
        elif kind == "Pipeline":
            p_tasks = spec.get("tasks")
            if isinstance(p_tasks, list):
                for pt in p_tasks:
                    if isinstance(pt, dict):
                        pt_name = str(pt.get("name") or "task")
                        raw_pt_spec = pt.get("taskSpec")
                        if isinstance(raw_pt_spec, dict):
                            tasks_to_inspect.append((pt_name, raw_pt_spec))
                        elif pt.get("matrix") and cfg.flag_unsupported_constructs:
                            desc = f"Pipeline task '{pt_name}' uses matrix expansion"
                            unsupported.append(desc)
                            findings.append(
                                Finding(
                                    rule_id="PG-TK-090",
                                    file=file_path,
                                    line=lines.get(id(pt)),
                                    column=None,
                                    job_id=pt_name,
                                    step_name=None,
                                    snippet="matrix:",
                                    message=desc,
                                    confidence=CONFIDENCE_MEDIUM,
                                )
                            )

        for job_id, t_spec in tasks_to_inspect:
            raw_steps = t_spec.get("steps")
            steps: list[Step] = []
            if isinstance(raw_steps, list):
                for st in raw_steps:
                    if not isinstance(st, dict):
                        continue
                    s_name = str(st.get("name") or "step")
                    s_line = lines.get(id(st))
                    s_klines = key_lines.get(id(st), {})
                    img = str(st.get("image") or "").strip()
                    if img and not _is_image_pinned(img):
                        findings.append(
                            Finding(
                                rule_id="PG-TK-001",
                                file=file_path,
                                line=s_klines.get("image", s_line),
                                column=None,
                                job_id=job_id,
                                step_name=s_name,
                                snippet=f"image: {img}",
                                message=f"Tekton step '{s_name}' image '{img}' lacks @sha256 digest",
                                confidence=CONFIDENCE_HIGH,
                            )
                        )

                    sec_ctx = st.get("securityContext")
                    if isinstance(sec_ctx, dict):
                        if (
                            sec_ctx.get("privileged") is True
                            or sec_ctx.get("allowPrivilegeEscalation") is True
                            or sec_ctx.get("runAsUser") == 0
                        ):
                            findings.append(
                                Finding(
                                    rule_id="PG-TK-002",
                                    file=file_path,
                                    line=s_klines.get("securityContext", s_line),
                                    column=None,
                                    job_id=job_id,
                                    step_name=s_name,
                                    snippet=f"securityContext: {sec_ctx}",
                                    message=f"Tekton step '{s_name}' requests privileged or root execution",
                                    confidence=CONFIDENCE_HIGH,
                                )
                            )

                    step_env: dict[str, Any] = {}
                    env_list = st.get("env")
                    if isinstance(env_list, list):
                        for env_item in env_list:
                            if not isinstance(env_item, dict):
                                continue
                            ek = str(env_item.get("name") or "")
                            ev = env_item.get("value")
                            step_env[ek] = ev
                            if _SENSITIVE_VAR_RE.search(ek) and _is_literal_secret_candidate(ev):
                                findings.append(
                                    Finding(
                                        rule_id="PG-TK-004",
                                        file=file_path,
                                        line=key_lines.get(id(env_item), {}).get("value", s_line),
                                        column=None,
                                        job_id=job_id,
                                        step_name=s_name,
                                        snippet=_safe_secret_var_snippet(ek),
                                        message=f"Tekton step '{s_name}' embeds literal secret in env '{ek}'",
                                        confidence=CONFIDENCE_HIGH,
                                    )
                                )

                    script_txt = st.get("script") if isinstance(st.get("script"), str) else ""
                    if not script_txt and isinstance(st.get("args"), list):
                        script_txt = " ".join(str(a) for a in st["args"])
                    if script_txt and _TEKTON_PARAM_RE.search(script_txt):
                        findings.append(
                            Finding(
                                rule_id="PG-TK-003",
                                file=file_path,
                                line=s_klines.get("script", s_line),
                                column=None,
                                job_id=job_id,
                                step_name=s_name,
                                snippet=script_txt[:160],
                                message=f"Tekton step '{s_name}' interpolates $(params.*) directly in script",
                                confidence=CONFIDENCE_HIGH,
                            )
                        )
                    steps.append(
                        Step(
                            name=s_name,
                            uses=f"docker://{img}" if img else None,
                            run=script_txt or None,
                            env=step_env,
                            line=s_line,
                        )
                    )
            jobs.append(
                Job(
                    id=job_id,
                    name=job_id,
                    runs_on="tekton",
                    permissions=None,
                    env={},
                    steps=steps,
                    line=lines.get(id(t_spec), 1),
                )
            )

    wf = Workflow(
        path=file_path,
        name=file_path,
        on="tekton",
        permissions=None,
        env={},
        jobs=jobs,
        expressions=[],
        line=1,
    )
    pr = ParseResult(workflow=wf, error=None, raw_text=text, path=file_path)
    shared = _run_shared_detectors(pr)
    return PlatformScanResult(
        platform="tekton",
        parse_result=pr,
        findings=_merge_sorted(findings, shared),
        suppressed=tuple(shared.suppressed),
        unsupported_constructs=tuple(unsupported),
    )


def scan_platform_text(
    platform: str,
    text: str,
    file_path: str,
    *,
    config: CiAdaptersConfig,
) -> PlatformScanResult:
    """Parse and scan CI config text for the requested platform when enabled."""
    if not config.enabled:
        raise CiFeatureDisabledError("CI platform adapters are disabled by policy (adapters.enabled=false)")
    normalized = platform.strip().lower()
    if normalized not in config.platforms:
        raise CiFeatureDisabledError(f"Platform '{normalized}' is not enabled in policy")
    if normalized == "gitlab":
        return _scan_gitlab(text, file_path, config)
    if normalized == "jenkins":
        return _scan_jenkins(text, file_path, config)
    if normalized == "circleci":
        return _scan_circleci(text, file_path, config)
    if normalized == "tekton":
        return _scan_tekton(text, file_path, config)
    raise CiFeatureDisabledError(f"Unsupported CI platform: {platform!r}")


def analyze_repository_workflow(
    text: str,
    file_path: str,
    *,
    platform: str = "github",
    config: PhaseFConfig | None = None,
) -> AnalysisResult | PlatformScanResult:
    """Unified wrapper guaranteeing byte-for-byte flag-off equivalence with security.workflow."""
    cfg = config or PhaseFConfig()
    if not cfg.adapters.enabled or platform.strip().lower() == "github":
        return analyze_workflow(parse_workflow_text(text, path=file_path))
    return scan_platform_text(platform, text, file_path, config=cfg.adapters)


def scan_platform_file(
    platform: str,
    path: str | Path,
    *,
    config: CiAdaptersConfig,
) -> PlatformScanResult:
    """Read file with strict size check before decoding/parsing and run platform adapter."""
    if not config.enabled:
        raise CiFeatureDisabledError("CI platform adapters are disabled by policy")
    target = Path(path)
    raw = target.read_bytes()
    if len(raw) > config.max_file_bytes:
        raise ValueError(
            f"CI file {target} exceeds max_file_bytes ({len(raw)} > {config.max_file_bytes})"
        )
    text = raw.decode("utf-8", errors="replace")
    return scan_platform_text(platform, text, str(target), config=config)
