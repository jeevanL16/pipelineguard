"""Verify the Gitleaks report handling without requiring the binary."""

import json
import sys
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scanner  # noqa: E402


def test_report_uses_temporary_path_and_omits_match_data(tmp_path):
    report_path = None

    def run(command, **_options):
        nonlocal report_path
        report_path = Path(command[command.index("--report-path") + 1])
        assert not report_path.is_relative_to(tmp_path)
        assert "--redact=100" in command
        report_path.write_text(json.dumps([{
            "RuleID": "sample-rule", "Secret": "sensitive value", "Match": "sensitive context",
        }]), encoding="utf-8")
        return CompletedProcess(command, 0)

    with patch.object(scanner.subprocess, "run", side_effect=run):
        assert scanner.run_gitleaks(tmp_path) == [{"RuleID": "sample-rule"}]
    assert report_path is not None and not report_path.exists()


def test_scanner_errors_omit_subprocess_output(tmp_path):
    with patch.object(scanner.subprocess, "run", return_value=CompletedProcess([], 2, stderr="sensitive output")):
        with pytest.raises(scanner.ScannerError, match=r"exit code 2") as exc:
            scanner.run_gitleaks(tmp_path)
    assert "sensitive output" not in str(exc.value)
