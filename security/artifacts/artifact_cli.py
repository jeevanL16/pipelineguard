"""
PipelineGuard - Artifact Security command line (Week 5)

Usage (run from security/artifacts/):

    python3 artifact_cli.py hash   <artifact>
    python3 artifact_cli.py verify <artifact> --expected <sha256>
    python3 artifact_cli.py verify <artifact> --hashes-file <file>

Exit codes (same convention as the secrets scanner):
    0  PASS   - hash matches the trusted expected hash
    1  BLOCK  - hash mismatch, possible tampering (event printed)
    2  ERROR  - the check itself failed (missing artifact, invalid or
                missing expected hash, ...). Treated as BLOCK; it is
                never reported as a successful verification.

Add --json to `verify` to print the result (including the security
event on a mismatch) as JSON, e.g. for the FastAPI backend.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence

if __package__:
    _cur_dir = os.path.dirname(os.path.abspath(__file__))
    if _cur_dir not in sys.path:
        sys.path.insert(0, _cur_dir)

from artifact_hashing import ArtifactHashError, calculate_sha256  # type: ignore[import-not-found]
from artifact_verifier import (  # type: ignore[import-not-found]
    EXIT_ERROR,
    OUTCOME_MATCH,
    OUTCOME_MISMATCH,
    verify_artifact,
    verify_artifact_from_hashes_file,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="artifact_cli.py",
        description="PipelineGuard artifact integrity tools",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    hash_cmd = sub.add_parser("hash", help="print the SHA-256 of an artifact")
    hash_cmd.add_argument("artifact")

    verify_cmd = sub.add_parser("verify", help="verify an artifact against a trusted hash")
    verify_cmd.add_argument("artifact")
    source = verify_cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--expected", help="expected SHA-256 (64 hex characters)")
    source.add_argument(
        "--hashes-file",
        help="trusted hashes file (sha256sum format) stored separately from the artifact",
    )
    verify_cmd.add_argument("--json", action="store_true", help="print the result as JSON")
    verify_cmd.add_argument("--verify-signature", dest="verify_signature", help="optional signature file path")
    verify_cmd.add_argument(
        "--signer-backend",
        choices=["ed25519", "cosign"],
        default="ed25519",
        help="signature backend when verifying signatures",
    )
    verify_cmd.add_argument("--public-key", help="optional Ed25519 public key PEM path")
    verify_cmd.add_argument("--provenance", help="optional SLSA provenance attestation JSON path")
    verify_cmd.add_argument("--artifact-policy", help="optional Phase D integrity policy YAML path")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "hash":
        try:
            print(f"{calculate_sha256(args.artifact)}  {args.artifact}")
        except ArtifactHashError as error:
            print(f"[x] Hashing error: {error}")
            return int(EXIT_ERROR)
        return 0

    if args.hashes_file:
        result = verify_artifact_from_hashes_file(args.artifact, args.hashes_file)
    else:
        result = verify_artifact(args.artifact, args.expected)

    integrity_requested = bool(
        getattr(args, "verify_signature", None)
        or getattr(args, "provenance", None)
        or getattr(args, "artifact_policy", None)
        or os.getenv("PIPELINEGUARD_ARTIFACT_INTEGRITY_ENABLED", "false").lower() == "true"
    )
    integrity_details = None
    final_exit = int(result.exit_code)
    if integrity_requested and result.outcome == OUTCOME_MATCH:
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if repo_root not in sys.path:
            sys.path.insert(0, repo_root)
        from security.integration.g0_hooks import verify_artifact_integrity_hook

        integrity_details = verify_artifact_integrity_hook(
            artifact_path=args.artifact,
            signature_path=getattr(args, "verify_signature", None),
            signer_backend=getattr(args, "signer_backend", "ed25519"),
            public_key_path=getattr(args, "public_key", None),
            provenance_path=getattr(args, "provenance", None),
            policy_path=getattr(args, "artifact_policy", None),
        )
        if not integrity_details.get("ok", False):
            final_exit = 1

    if args.json:
        payload = result.to_dict()
        if integrity_details is not None:
            payload["integrity"] = integrity_details
        print(json.dumps(payload, indent=2))
        return final_exit

    print("[*] PipelineGuard Artifact Verification")
    print(f"[*] Artifact: {result.artifact}")

    if result.outcome == OUTCOME_MATCH:
        print(f"[+] Expected: {result.expected_hash}")
        print(f"[+] Actual:   {result.actual_hash}")
        print("[+] Hashes match - artifact integrity verified.")
    elif result.outcome == OUTCOME_MISMATCH:
        print(f"[!] Expected: {result.expected_hash}")
        print(f"[!] Actual:   {result.actual_hash}")
        print("[!] Hash mismatch - possible artifact tampering detected.")
        print(
            f"[!] Security event created: {result.event['event_type']} "
            f"(severity {result.event['severity']}, rule {result.event['rule']})"
        )
    else:
        print(f"[x] Verification error: {result.error}")

    if integrity_details is not None:
        sig_info = integrity_details.get("signature")
        if sig_info is not None:
            print(f"[{'+' if sig_info['verified'] else '!'}] Signature ({sig_info['backend']}): {sig_info['message']}")
        prov_info = integrity_details.get("provenance")
        if prov_info is not None:
            print(
                f"[{'+' if prov_info['verified'] else '!'}] SLSA Provenance (L{prov_info['achieved_slsa_level']}): "
                f"{'; '.join(prov_info['failures']) or 'verified'}"
            )

    print(f"[{'+' if (result.decision == 'PASS' and final_exit == 0) else '!'}] Result: {'PASS' if final_exit == 0 else 'BLOCK'}")
    return final_exit


if __name__ == "__main__":
    sys.exit(main())
