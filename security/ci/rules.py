"""Platform-specific, telemetry, and dependency-vetting rule definitions for Phase F."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

from security.workflow.rules import REGISTRY as WORKFLOW_REGISTRY
from security.workflow.rules import Action, Rule, Severity

_PLATFORM_RULE_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"^PG-(?:GL|JK|CC|TK|TL|DV)-\d{3}$"
)


@dataclass(frozen=True)
class PlatformRule:
    """Descriptor for Phase F security rules extending PipelineGuard without mutating PG-WF-*."""

    id: str
    title: str
    description: str
    severity: Severity
    action: Action
    cwe: str
    remediation: str
    references: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not _PLATFORM_RULE_ID_RE.match(self.id):
            raise ValueError(f"Invalid Phase F rule ID {self.id!r}")


_PHASE_F_RULES: Final[tuple[PlatformRule, ...]] = (
    # GitLab CI
    PlatformRule(
        id="PG-GL-001",
        title="Unpinned container image in GitLab CI",
        description="Job or default container image omits an immutable sha256 digest or uses :latest.",
        severity=Severity.HIGH,
        action=Action.WARN,
        cwe="CWE-829",
        remediation="Pin the image reference using image@sha256:<64-hex-digest>.",
    ),
    PlatformRule(
        id="PG-GL-002",
        title="Privileged Docker-in-Docker or disabled TLS verification in GitLab CI",
        description="Pipeline enables docker:dind or disables DOCKER_TLS_CERTDIR, weakening runner isolation.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-250",
        remediation="Avoid privileged dind services or enable TLS cert verification and rootless builds.",
    ),
    PlatformRule(
        id="PG-GL-003",
        title="Hardcoded secret candidate in GitLab CI variables",
        description="A CI variable assignment contains a high-risk credential literal instead of protected runner variables.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-798",
        remediation="Store sensitive values in GitLab CI/CD masked/protected variables or an external secret manager.",
    ),
    PlatformRule(
        id="PG-GL-004",
        title="Untrusted merge-request or external-branch trigger condition",
        description="Job triggers on merge_request_event or unrestricted branch patterns while exposing privileged scripts.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-284",
        remediation="Restrict deployment or privileged jobs to protected branches and verified merge trains.",
    ),
    PlatformRule(
        id="PG-GL-005",
        title="Shell injection via untrusted GitLab CI variable",
        description="Attacker-controlled GitLab MR or commit metadata variable is interpolated directly into shell script.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-78",
        remediation="Sanitize or validate untrusted MR/commit metadata variables before passing to shell commands.",
    ),
    PlatformRule(
        id="PG-GL-090",
        title="Unsupported or unsafe GitLab CI construct",
        description="GitLab CI construct (such as !reference or external remote include) cannot be safely normalized.",
        severity=Severity.INFO,
        action=Action.WARN,
        cwe="CWE-20",
        remediation="Review and inline or explicitly verify unsupported GitLab CI constructs.",
    ),
    # Jenkinsfile
    PlatformRule(
        id="PG-JK-001",
        title="Non-declarative Jenkinsfile or dynamic Groovy construct",
        description="Scripted pipeline block, @Grab, evaluate(), or arbitrary Groovy code detected; execution is never performed.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-94",
        remediation="Restrict Jenkinsfiles to declarative pipeline syntax and move complex logic into reviewed shared libraries.",
    ),
    PlatformRule(
        id="PG-JK-002",
        title="Hardcoded credential literal in Jenkinsfile environment",
        description="Jenkinsfile environment block assigns a credential literal instead of using credentials('id').",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-798",
        remediation="Use Jenkins Credentials Binding with credentials('credential-id').",
    ),
    PlatformRule(
        id="PG-JK-003",
        title="Unpinned container image in Jenkins agent",
        description="Declarative Docker/Kubernetes agent specifies an image without a sha256 digest.",
        severity=Severity.HIGH,
        action=Action.WARN,
        cwe="CWE-829",
        remediation="Pin the agent container image to an immutable @sha256:<digest>.",
    ),
    PlatformRule(
        id="PG-JK-004",
        title="Groovy string interpolation command injection in Jenkins sh step",
        description="Double-quoted sh step interpolates untrusted change/parameter variable via Groovy GString.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-78",
        remediation="Use single-quoted sh '...' and read parameters from sanitized environment variables.",
    ),
    PlatformRule(
        id="PG-JK-005",
        title="Untrusted PR/generic webhook trigger in Jenkinsfile",
        description="Pipeline configures permissive pull-request or generic webhook triggers.",
        severity=Severity.MEDIUM,
        action=Action.WARN,
        cwe="CWE-284",
        remediation="Require build authorization and restrict PR triggers from forked repositories.",
    ),
    PlatformRule(
        id="PG-JK-090",
        title="Unsupported declarative Jenkinsfile directive or syntax",
        description="Jenkinsfile contains a declarative block or construct outside the supported safe parser subset.",
        severity=Severity.INFO,
        action=Action.WARN,
        cwe="CWE-20",
        remediation="Inspect the flagged declarative directive manually for security implications.",
    ),
    # CircleCI
    PlatformRule(
        id="PG-CC-001",
        title="Unpinned CircleCI orb or container image",
        description="Orb version uses @volatile/@dev or mutable semver instead of exact pinned version, or image lacks @sha256.",
        severity=Severity.HIGH,
        action=Action.WARN,
        cwe="CWE-829",
        remediation="Pin CircleCI images by @sha256 digest and avoid mutable/dev orb tags.",
    ),
    PlatformRule(
        id="PG-CC-002",
        title="Hardcoded secret candidate in CircleCI environment",
        description="CircleCI environment variable defines a literal API token or secret.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-798",
        remediation="Use CircleCI restricted Contexts instead of committing secret literals in config.yml.",
    ),
    PlatformRule(
        id="PG-CC-003",
        title="Privileged CircleCI remote Docker or machine executor",
        description="Job enables setup_remote_docker or privileged machine executor without isolation notes.",
        severity=Severity.MEDIUM,
        action=Action.WARN,
        cwe="CWE-250",
        remediation="Restrict remote Docker usage to hardened jobs and specify an explicit pinned version.",
    ),
    PlatformRule(
        id="PG-CC-004",
        title="Command injection via CircleCI pipeline parameters in run step",
        description="CircleCI << pipeline.* >> parameter is interpolated inside a shell run command.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-78",
        remediation="Bind pipeline parameters to quoted environment variables prior to shell evaluation.",
    ),
    PlatformRule(
        id="PG-CC-005",
        title="Unrestricted workflow context exposure on non-protected branches",
        description="CircleCI workflow grants a secret context without branch/tag filters.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-284",
        remediation="Restrict sensitive CircleCI contexts with filters.branches.only.",
    ),
    PlatformRule(
        id="PG-CC-090",
        title="Unsupported CircleCI construct",
        description="CircleCI config uses dynamic config or unsupported YAML syntax.",
        severity=Severity.INFO,
        action=Action.WARN,
        cwe="CWE-20",
        remediation="Review generated/dynamic CircleCI config output separately.",
    ),
    # Tekton
    PlatformRule(
        id="PG-TK-001",
        title="Unpinned container image in Tekton Task step",
        description="Tekton step image omits a @sha256 digest or uses :latest.",
        severity=Severity.HIGH,
        action=Action.WARN,
        cwe="CWE-829",
        remediation="Pin Tekton Task step images with @sha256:<64-hex-digest>.",
    ),
    PlatformRule(
        id="PG-TK-002",
        title="Privileged Tekton securityContext or hostPath volume",
        description="Tekton step requests privileged mode, privilege escalation, root UID 0, or hostPath volume mount.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-250",
        remediation="Set allowPrivilegeEscalation: false, runAsNonRoot: true, and avoid hostPath mounts.",
    ),
    PlatformRule(
        id="PG-TK-003",
        title="Command injection via Tekton parameter substitution in script",
        description="Tekton $(params.*) expression is interpolated directly inside an inline step script.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-78",
        remediation="Pass Tekton params via environment variables and reference \"$PARAM\" in scripts.",
    ),
    PlatformRule(
        id="PG-TK-004",
        title="Plaintext secret value in Tekton step env",
        description="Tekton env entry embeds a literal credential instead of using valueFrom.secretKeyRef.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-798",
        remediation="Reference Kubernetes Secrets through env[].valueFrom.secretKeyRef.",
    ),
    PlatformRule(
        id="PG-TK-090",
        title="Unsupported Tekton resource or step construct",
        description="Tekton YAML manifest uses a construct outside supported Task/Pipeline normalization.",
        severity=Severity.INFO,
        action=Action.WARN,
        cwe="CWE-20",
        remediation="Inspect custom Tekton CRDs or matrix constructs manually.",
    ),
    # Runtime Telemetry
    PlatformRule(
        id="PG-TL-001",
        title="Unexpected command observed in pipeline run logs",
        description="Runtime log analysis detected a command outside the configured command baseline.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-78",
        remediation="Inspect the CI job execution logs and add approved tooling to allowed_commands.",
    ),
    PlatformRule(
        id="PG-TL-002",
        title="New outbound network host contacted during run",
        description="Run contacted an external hostname/IP not present in the configured baseline.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-200",
        remediation="Verify whether the outbound connection is legitimate or indicates exfiltration.",
    ),
    PlatformRule(
        id="PG-TL-003",
        title="Unexpected protected file modification during run",
        description="Telemetry recorded writes or diffs to protected repository/workflow files.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-494",
        remediation="Investigate unauthorized workflow, lockfile, or infrastructure template changes.",
    ),
    PlatformRule(
        id="PG-TL-004",
        title="Abnormal job duration or resource utilization",
        description="Job execution exceeded configured runtime, CPU, or memory anomaly thresholds.",
        severity=Severity.MEDIUM,
        action=Action.WARN,
        cwe="CWE-400",
        remediation="Investigate infinite loops, cryptomining activity, or runner saturation.",
    ),
    PlatformRule(
        id="PG-TL-005",
        title="Secret exposure detected in ingested CI run logs",
        description="Phase E secret scanner identified credential material in CI logs; value redacted.",
        severity=Severity.CRITICAL,
        action=Action.BLOCK,
        cwe="CWE-532",
        remediation="Revoke and rotate the exposed credential immediately.",
    ),
    PlatformRule(
        id="PG-TL-006",
        title="Webhook signature or replay window verification failure",
        description="Incoming CI webhook failed HMAC signature verification or timestamp/replay checks.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-345",
        remediation="Reject the webhook and rotate webhook secrets if tampering is suspected.",
    ),
    # Dependency Vetting
    PlatformRule(
        id="PG-DV-001",
        title="Unpinned CI action, orb, or container dependency",
        description="External CI dependency lacks an immutable 40-hex commit SHA or sha256 digest.",
        severity=Severity.HIGH,
        action=Action.WARN,
        cwe="CWE-829",
        remediation="Pin the component reference to a full commit SHA or sha256 digest.",
    ),
    PlatformRule(
        id="PG-DV-002",
        title="Known vulnerability reported by OSV database",
        description="CycloneDX component matched a known security advisory from OSV or offline cache.",
        severity=Severity.HIGH,
        action=Action.BLOCK,
        cwe="CWE-1104",
        remediation="Upgrade or patch the vulnerable dependency version.",
    ),
    PlatformRule(
        id="PG-DV-003",
        title="Malformed or oversized CycloneDX SBOM input",
        description="SBOM ingestion rejected malformed, non-CycloneDX, or size-limit-exceeded input.",
        severity=Severity.MEDIUM,
        action=Action.BLOCK,
        cwe="CWE-20",
        remediation="Generate a valid CycloneDX JSON BOM within configured size limits.",
    ),
)

PLATFORM_REGISTRY: Final[dict[str, PlatformRule]] = {r.id: r for r in _PHASE_F_RULES}


def lookup_any_rule(rule_id: str) -> Rule | PlatformRule:
    """Resolve either an original PG-WF-* rule or a Phase F PlatformRule."""
    if rule_id in WORKFLOW_REGISTRY:
        return WORKFLOW_REGISTRY[rule_id]
    if rule_id in PLATFORM_REGISTRY:
        return PLATFORM_REGISTRY[rule_id]
    raise KeyError(f"Unknown rule ID {rule_id!r}")
