"""
PipelineGuard - Secret Scanner (Week 3)

Runs Gitleaks against a target directory, turns any findings into
PipelineGuard security events, and reports a simple PASS/BLOCK
result.

The actual secret value reported by Gitleaks is never read or
printed by this script.
"""

import json
import os
import subprocess  # nosec B404
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from severity import get_severity
from events import build_events


class ScannerError(Exception):
    """Raised when Gitleaks itself could not be run successfully.
    This is different from Gitleaks running fine and finding secrets."""
    pass


# Path to the Gitleaks config that extends the default rule set and
# allowlists PipelineGuard's own intentional test fixtures
# (security/secrets/test/ and security/secrets/tests/). Resolved
# relative to this file, not the caller's current directory, so the
# exclusion applies no matter where scanner.py is run from.
GITLEAKS_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".gitleaks.toml"
)


def run_gitleaks(target="."):
    """
    Run Gitleaks against `target` and return the list of findings
    (an empty list if no secrets were found).

    Raises ScannerError if Gitleaks could not be run at all (for
    example, the binary is missing, or Gitleaks reports a real
    execution error rather than "leaks found").
    """
    with TemporaryDirectory(prefix="pipelineguard-scan-") as directory:
        report_file = Path(directory) / "report.json"
        command = [
            "gitleaks", "dir", str(Path(target).resolve()),
            "--config", GITLEAKS_CONFIG_PATH,
            "--report-format", "json",
            "--report-path", str(report_file),
            "--redact=100",
            # Findings still exit successfully. Real scan errors use a different exit code.
            "--exit-code", "0", "--no-banner",
        ]
        try:
            # Gitleaks receives fixed arguments and an absolute scan path without a shell.
            result = subprocess.run(  # nosec B603
                command, capture_output=True, text=True, timeout=600,
            )
        except FileNotFoundError as error:
            raise ScannerError("Could not run Gitleaks. Is it installed and on PATH?") from error
        except subprocess.TimeoutExpired:
            raise ScannerError("Gitleaks did not finish within the scan time limit.") from None

        if result.returncode != 0:
            raise ScannerError(f"Gitleaks could not complete the scan (exit code {result.returncode}).")
        try:
            with report_file.open(encoding="utf-8") as report:
                findings = json.load(report)
        except FileNotFoundError:
            return []
        except (ValueError, OSError):
            raise ScannerError("Gitleaks report could not be read.") from None

        if findings is None:
            return []
        if not isinstance(findings, list) or any(not isinstance(item, dict) for item in findings):
            raise ScannerError("Gitleaks report has an invalid format.")
        return [
            {key: value for key, value in item.items() if key not in {"Secret", "Match"}}
            for item in findings
        ]


def print_finding(finding: dict) -> None:
    """Print one finding's safe (non-secret) details to the terminal."""
    rule_id = finding.get("RuleID")
    severity = get_severity(rule_id)

    print("\n--- Secret Finding ---")
    print("Rule:", rule_id)
    print("File:", finding.get("File"))
    print("Line:", finding.get("StartLine"))
    print("Severity:", severity)
    print("Action: BLOCK")


def scan(target=".") -> tuple:
    """
    Run a full scan and return (findings, events).
    Kept separate from main() so tests can call it directly.
    """
    findings = run_gitleaks(target)
    events = build_events(findings)
    return findings, events


def main():
    print("[*] PipelineGuard Secret Scanner")
    print("[*] Running Gitleaks...")

    try:
        findings, events = scan(".")
    except ScannerError as error:
        print(f"[x] Scanner error: {error}")
        # Exit code 2: the scan itself did not complete. This is
        # different from "clean" (0) or "secrets found" (1), so a
        # CI pipeline can tell the difference later.
        sys.exit(2)

    if not findings:
        print("[+] No secrets detected.")
        print("[+] Result: PASS")
        sys.exit(0)

    print(f"[!] Secrets detected: {len(findings)}")

    for finding in findings:
        print_finding(finding)

    print(f"\n[!] {len(events)} PipelineGuard security event(s) created.")
    print("[!] Result: BLOCK")
    # Exit code 1: secrets were found. A CI step can check this
    # exit code to fail the pipeline.
    sys.exit(1)


if __name__ == "__main__":
    main()
