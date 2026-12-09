"""Tests for E1/E4 streaming log & env secret scanner, ReDoS bounds, false positives, and redaction."""

from __future__ import annotations

import logging
import os
import time
import uuid
from pathlib import Path

from security.secrets.protection.config import LogScannerConfig, load_secrets_config_file
from security.secrets.protection.log_scanner import LogEnvScanner
from security.secrets.protection.redact import SecretRedactingFilter, redact_exception_and_traceback


def _make_pat() -> str:
    return "ghp_" + ("Ab3Cd4Ef5Gh6Ij7Kl8Mn" * 2)


def _make_aws_key() -> str:
    return "AKIA" + "Q7W8E9R0T1Y2U3I4"


def test_flag_off_equivalence_and_example_config(tmp_path: Path) -> None:
    cfg = load_secrets_config_file(Path("security/secrets/protection/secrets_policy.example.yml"))
    assert cfg.enabled is False
    assert cfg.dry_run is True
    assert cfg.scanner.enabled is False
    assert cfg.scanner.preview_mode == "none"

    scanner_off = LogEnvScanner(cfg.scanner)
    assert scanner_off.scan_stream([f"TOKEN={_make_pat()}\n"]) == []
    assert scanner_off.scan_env_map({"AWS_SECRET": _make_aws_key()}) == []


def test_secret_split_across_small_chunks_and_huge_lines() -> None:
    pat = _make_pat()
    cfg = LogScannerConfig(
        enabled=True,
        max_line_length=128,
        chunk_overlap_chars=64,
        entropy_threshold=4.2,
        preview_mode="none",
    )
    scanner = LogEnvScanner(cfg)

    # Split the secret across tiny 5-char chunks AND span across a >128-char line boundary
    payload = ("noise " * 20) + "secret=" + pat + " trailing"
    chunks = [payload[i : i + 5] for i in range(0, len(payload), 5)]
    findings = scanner.scan_stream(chunks, source_name="build.log")

    assert len(findings) >= 1
    assert any(f.rule_id == "github-pat" for f in findings)
    for finding in findings:
        assert finding.preview == "[REDACTED]"
        assert pat not in str(finding)
        assert pat not in str(finding.event)
        assert finding.event is not None
        assert finding.event["event_type"] == "secret_exposure"
        assert finding.event["action"] == "BLOCK"


def test_binary_garbage_and_file_streaming_safe(tmp_path: Path) -> None:
    aws_key = _make_aws_key()
    bin_file = tmp_path / "mixed.bin"
    bin_file.write_bytes(b"\x00\xff\xfe\x80\x99\x00" + f" key={aws_key}\n".encode("utf-8") + os.urandom(256))

    scanner = LogEnvScanner(LogScannerConfig(enabled=True, max_line_length=256, chunk_overlap_chars=64))
    findings = scanner.scan_file(bin_file, read_chunk_bytes=16)

    assert any(f.rule_id == "aws-access-token" for f in findings)
    assert all(aws_key not in str(f) for f in findings)


def test_redos_pathological_inputs_complete_within_time_budget() -> None:
    scanner = LogEnvScanner(LogScannerConfig(enabled=True, max_line_length=4096, chunk_overlap_chars=128))
    pathological = [
        "api_key=" + ("a" * 50_000) + "!",
        "token=" + ("x=" * 25_000),
        "-----BEGIN " + ("A " * 10_000),
    ]
    start = time.monotonic()
    res = scanner.scan_stream(pathological)
    elapsed = time.monotonic() - start
    assert elapsed < 1.5
    assert isinstance(res, list)


def test_false_positive_corpus_ignored() -> None:
    scanner = LogEnvScanner(
        LogScannerConfig(
            enabled=True,
            entropy_threshold=4.0,
            min_entropy_token_length=20,
            max_entropy_token_length=128,
        )
    )
    benign_lines = [
        f"commit_sha256={'a1b2c3d4e5f60718' * 4}\n",
        f"request_uuid={uuid.uuid4()}\n",
        "integrity=sha512-z4PhNX7vuL3xVChQ1m2AB9Yg5AULVxXcg/SpIdNs6c5H0NE8XYXysP+DGNKHfuwvY7kxvUdBeoGlODJ6+SfaPg==\n",
        "logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ==\n",
        "status=aaaaaaaaaaaaabbbbbbbbbbbb\n",
    ]
    assert scanner.scan_stream(benign_lines) == []


def test_env_map_key_hints_and_exception_log_redaction() -> None:
    pat = _make_pat()
    raw_pw = "CorrectHorse99Battery!"
    scanner = LogEnvScanner(
        LogScannerConfig(
            enabled=True,
            env_key_hints=("SECRET", "PASSWORD", "TOKEN"),
            env_key_allowlist=("PATH", "HOME"),
        )
    )
    findings = scanner.scan_env_map(
        {
            "PATH": "/usr/local/bin:" + ("aB1cD2eF" * 4),
            "DB_PASSWORD": raw_pw,
            "GH_TOKEN": pat,
            "DEBUG_FLAG": "true",
        }
    )
    rules = {f.rule_id for f in findings}
    assert "env-secret-hint" in rules
    assert "github-pat" in rules
    assert all(raw_pw not in str(f) and pat not in str(f) for f in findings)

    # Redaction in exceptions, tracebacks, and debug logs
    filt = SecretRedactingFilter(extra_secrets=(raw_pw, pat))
    log = logging.getLogger("test.redaction")
    records: list[str] = []

    class _CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(self.format(record))

    handler = _CaptureHandler()
    handler.addFilter(filt)
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    try:
        try:
            raise RuntimeError(f"Connection failed with password={raw_pw} and token={pat}")
        except RuntimeError as exc:
            tb_safe = redact_exception_and_traceback(exc, extra_secrets=(raw_pw, pat))
            log.exception("Failed authenticating with %s", pat)
    finally:
        log.removeHandler(handler)

    assert raw_pw not in tb_safe and pat not in tb_safe
    assert "[REDACTED]" in tb_safe
    assert records and raw_pw not in records[0] and pat not in records[0]
