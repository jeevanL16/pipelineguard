"""Generate the dashboard's sample report from the packaged workflow analyzer."""

import difflib
import hashlib
import json
from pathlib import Path

from security.workflow.analyzer import analyze_workflow
from security.workflow.parser import parse_workflow_text
from security.workflow.reporter import compute_exit_code, report_json
from security.workflow.risk import calculate_risk
from security.workflow.rules import REGISTRY

DASHBOARD = Path(__file__).resolve().parents[1]
SOURCE = ".github/workflows/build.yml"
# This is the scan-run risk gate used by the console, independent of CLI rule exits.
GATE_THRESHOLD = 70


def snippet_line(code: str, snippet: str) -> int | None:
    snippet_lines = snippet.strip().splitlines()
    if not snippet_lines:
        return None
    last_line = snippet_lines[-1].strip()
    matches = [number for number, line in enumerate(code.splitlines(), 1) if line.strip() == last_line]
    return matches[0] if len(matches) == 1 else None


def scan(code: str) -> dict:
    parsed = parse_workflow_text(code, SOURCE)
    workflow = parsed.workflow
    if not parsed.ok or workflow is None:
        raise ValueError(f"Sample fixture failed to parse: {parsed.error}")
    result = analyze_workflow(parsed)
    report = json.loads(report_json(result))
    risk = calculate_risk(result.findings, workflow)
    report["risk"] = {"score": risk.score, "grade": risk.grade}
    report["gate"] = "BLOCK" if risk.score >= GATE_THRESHOLD else "PASS"
    report["exitCode"] = compute_exit_code(result)
    canonical = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "path": SOURCE,
        "code": code,
        "findings": [
            {**finding, "sourceLine": snippet_line(code, finding["snippet"]) or finding["line"]}
            for finding in report["findings"]
        ],
        "score": risk.score,
        "grade": risk.grade,
        "gate": report["gate"],
        "exitCode": report["exitCode"],
        "evidenceDigest": hashlib.sha256(canonical).hexdigest(),
        "workflowDigest": hashlib.sha256(code.encode("utf-8")).hexdigest(),
        "jobs": [
            {
                "id": job.id,
                "steps": [
                    {"label": step.name or step.uses or "Run command", "line": step.line}
                    for step in job.steps
                ],
            }
            for job in workflow.jobs
        ],
    }


def main() -> None:
    code = (DASHBOARD / "fixtures" / "build.yml").read_text(encoding="utf-8")
    fixed = (DASHBOARD / "fixtures" / "build.fixed.yml").read_text(encoding="utf-8")
    before, after = scan(code), scan(fixed)
    if before["gate"] != "BLOCK" or after["gate"] != "PASS":
        raise ValueError("Sample fixtures must demonstrate a blocked and a passing risk gate")
    if not any(
        finding["rule_id"] == "PG-WF-019" and finding["sourceLine"]
        and finding["snippet"].startswith("uses: actions/checkout@")
        for finding in before["findings"]
    ):
        raise ValueError("The sample must have a locatable mutable checkout reference")
    diff = list(difflib.unified_diff(code.splitlines(), fixed.splitlines(), SOURCE, SOURCE, lineterm=""))
    rules = [
        {"id": rule.id, "title": rule.title, "severity": rule.severity.name, "action": rule.action.name,
         "cwe": rule.cwe, "remediation": rule.remediation}
        for rule in REGISTRY.values()
        if int(rule.id.rsplit("-", 1)[1]) < 900
    ]
    destination = DASHBOARD / "src" / "generated"
    destination.mkdir(parents=True, exist_ok=True)
    for name, data in (
        ("sampleScan", {"threshold": GATE_THRESHOLD, "before": before, "after": after, "diff": diff}),
        ("workflowCatalog", rules),
    ):
        (destination / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
