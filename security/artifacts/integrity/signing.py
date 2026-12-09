"""Artifact Signer implementations: CosignSigner (CLI subprocess) and LocalEd25519Signer."""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import subprocess  # nosec B404
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key

from security.artifacts.integrity.config import CosignConfig, Ed25519Config
from security.artifacts.integrity.hashing_bridge import ArtifactHashError, compute_artifact_sha256
from security.artifacts.integrity.models import SignatureResult, Signer
from security.response.redact import redact_secrets

_ED25519_DOMAIN = b"pipelineguard-artifact-ed25519-v1:"


def _validate_regular_path(path: Path, *, must_exist: bool) -> str | None:
    if path.is_symlink():
        return f"Refusing symlink path: {path}"
    if must_exist and not path.is_file():
        return f"Required regular file not found: {path}"
    return None


def _resolve_cosign_binary(binary_path: str) -> str | None:
    candidate = Path(binary_path)
    if candidate.is_absolute() or os.sep in binary_path or "/" in binary_path:
        if candidate.is_file() and not candidate.is_symlink():
            return str(candidate)
        return None
    return shutil.which(binary_path)


class CosignSigner(Signer):
    """Sigstore Cosign subprocess signer/verifier supporting keyed and keyless modes."""

    backend_name = "cosign"

    def __init__(self, config: CosignConfig) -> None:
        self._config = config

    def _run_cosign(
        self,
        args: list[str],
        *,
        artifact_path: Path,
        signature_path: Path,
        extra_env: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        resolved = _resolve_cosign_binary(self._config.binary_path)
        if not resolved:
            raise FileNotFoundError(f"Cosign binary '{self._config.binary_path}' was not found on PATH")
        env = os.environ.copy()
        if extra_env:
            env.update(extra_env)
        cmd = [resolved, *args]
        proc = subprocess.run(  # nosec B603
            cmd,
            capture_output=True,
            text=True,
            timeout=self._config.timeout_seconds,
            shell=False,
            env=env,
        )
        return proc.returncode, redact_secrets(proc.stdout), redact_secrets(proc.stderr)

    def sign(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        """Invoke cosign sign-blob strictly with validated argument list (never shell=True)."""
        err = _validate_regular_path(artifact_path, must_exist=True) or _validate_regular_path(
            signature_path, must_exist=False
        )
        if err:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=err,
            )

        try:
            digest = compute_artifact_sha256(artifact_path)
        except ArtifactHashError as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=str(exc),
            )

        resolved_art = str(artifact_path.resolve())
        resolved_sig = str(signature_path.resolve())
        if resolved_art.startswith("-") or resolved_sig.startswith("-"):
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message="Artifact and signature filenames must not start with '-'",
            )

        signature_path.parent.mkdir(parents=True, exist_ok=True)
        args = ["sign-blob", "--yes", "--output-signature", resolved_sig]
        if self._config.mode == "keyed":
            if not self._config.key_ref:
                return SignatureResult(
                    ok=False,
                    verified=False,
                    backend=self.backend_name,
                    mode=self._config.mode,
                    artifact_path=str(artifact_path),
                    signature_path=str(signature_path),
                    artifact_sha256=digest,
                    message="cosign.key_ref is required in keyed mode",
                )
            args.extend(["--key", self._config.key_ref])
        elif self._config.rekor_url:
            args.extend(["--rekor-url", self._config.rekor_url])

        args.extend(["--", resolved_art])

        try:
            rc, out, err_out = self._run_cosign(args, artifact_path=artifact_path, signature_path=signature_path)
        except FileNotFoundError as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=str(exc),
            )
        except subprocess.TimeoutExpired:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=f"Cosign timed out after {self._config.timeout_seconds}s",
            )

        if rc != 0 or not signature_path.is_file() or signature_path.stat().st_size == 0:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=f"Cosign sign-blob failed (exit {rc}): {err_out or out}".strip(),
            )

        return SignatureResult(
            ok=True,
            verified=True,
            backend=self.backend_name,
            mode=self._config.mode,
            artifact_path=str(artifact_path),
            signature_path=str(signature_path),
            artifact_sha256=digest,
            message="Artifact signed with cosign",
        )

    def verify(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        """Verify an artifact signature via cosign verify-blob (strict fail-closed checks)."""
        err = _validate_regular_path(artifact_path, must_exist=True) or _validate_regular_path(
            signature_path, must_exist=True
        )
        if err:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=err,
            )

        if signature_path.stat().st_size == 0:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message="Signature file is empty",
            )

        try:
            digest = compute_artifact_sha256(artifact_path)
        except ArtifactHashError as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=str(exc),
            )

        resolved_art = str(artifact_path.resolve())
        resolved_sig = str(signature_path.resolve())
        args = ["verify-blob", "--signature", resolved_sig]
        if self._config.mode == "keyless":
            if not self._config.expected_identity or not self._config.oidc_issuer:
                return SignatureResult(
                    ok=False,
                    verified=False,
                    backend=self.backend_name,
                    mode=self._config.mode,
                    artifact_path=str(artifact_path),
                    signature_path=str(signature_path),
                    artifact_sha256=digest,
                    message="Keyless cosign verification requires both expected_identity and oidc_issuer",
                )
            args.extend(
                [
                    "--certificate-identity",
                    self._config.expected_identity,
                    "--certificate-oidc-issuer",
                    self._config.oidc_issuer,
                ]
            )
            if self._config.rekor_url:
                args.extend(["--rekor-url", self._config.rekor_url])
        else:
            if not self._config.key_ref:
                return SignatureResult(
                    ok=False,
                    verified=False,
                    backend=self.backend_name,
                    mode=self._config.mode,
                    artifact_path=str(artifact_path),
                    signature_path=str(signature_path),
                    artifact_sha256=digest,
                    message="cosign.key_ref is required in keyed verification mode",
                )
            args.extend(["--key", self._config.key_ref])

        args.extend(["--", resolved_art])

        try:
            rc, out, err_out = self._run_cosign(args, artifact_path=artifact_path, signature_path=signature_path)
        except FileNotFoundError as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=str(exc),
            )
        except subprocess.TimeoutExpired:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=f"Cosign verify timed out after {self._config.timeout_seconds}s",
            )

        if rc != 0:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode=self._config.mode,
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                artifact_sha256=digest,
                message=f"Cosign verification failed (exit {rc}): {err_out or out}".strip(),
            )

        return SignatureResult(
            ok=True,
            verified=True,
            backend=self.backend_name,
            mode=self._config.mode,
            artifact_path=str(artifact_path),
            signature_path=str(signature_path),
            artifact_sha256=digest,
            message="Cosign signature verified",
        )


class LocalEd25519Signer(Signer):
    """Offline Ed25519 artifact signer/verifier bound cryptographically to SHA-256."""

    backend_name = "local-ed25519"

    def __init__(self, config: Ed25519Config) -> None:
        self._config = config

    def _load_key_bytes(self, *, private: bool) -> bytes:
        env_var = self._config.private_key_env_var if private else self._config.public_key_env_var
        path_str = self._config.private_key_path if private else self._config.public_key_path

        if env_var:
            val = os.getenv(env_var, "").strip()
            if val:
                return val.encode("utf-8")

        if not path_str:
            kind = "private" if private else "public"
            raise ValueError(f"Ed25519 {kind} key path or env var must be configured")

        key_path = Path(path_str)
        if key_path.is_symlink() or not key_path.is_file():
            raise ValueError(f"Ed25519 key path must be a regular non-symlink file: {key_path}")

        if private and self._config.enforce_posix_permissions and hasattr(os, "geteuid"):
            mode = stat.S_IMODE(key_path.stat().st_mode)
            if mode & 0o077:
                raise ValueError(
                    f"Ed25519 private key {key_path} has overly permissive POSIX mode {oct(mode)}; "
                    "expected owner-only permissions (0600 or 0400)"
                )

        return key_path.read_bytes()

    def _load_private_key(self) -> Ed25519PrivateKey:
        raw = self._load_key_bytes(private=True)
        loaded = load_pem_private_key(raw, password=None)
        if not isinstance(loaded, Ed25519PrivateKey):
            raise ValueError("Configured key is not an Ed25519 private key")
        return loaded

    def _load_public_key(self) -> Ed25519PublicKey:
        raw = self._load_key_bytes(private=False)
        loaded = load_pem_public_key(raw)
        if not isinstance(loaded, Ed25519PublicKey):
            raise ValueError("Configured key is not an Ed25519 public key")
        return loaded

    @staticmethod
    def _signed_message(sha256_hex: str) -> bytes:
        return _ED25519_DOMAIN + sha256_hex.encode("ascii")

    def sign(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        err = _validate_regular_path(artifact_path, must_exist=True) or _validate_regular_path(
            signature_path, must_exist=False
        )
        if err:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode="ed25519",
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=err,
            )

        try:
            digest = compute_artifact_sha256(artifact_path)
            priv = self._load_private_key()
        except (ArtifactHashError, ValueError) as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode="ed25519",
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=str(exc),
            )

        raw_sig = priv.sign(self._signed_message(digest))
        envelope = {
            "schema_version": "1.0.0",
            "algorithm": "ed25519-sha256",
            "sha256": digest,
            "signature_b64": base64.b64encode(raw_sig).decode("ascii"),
        }
        signature_path.parent.mkdir(parents=True, exist_ok=True)
        signature_path.write_text(json.dumps(envelope, indent=2, sort_keys=True), encoding="utf-8")
        return SignatureResult(
            ok=True,
            verified=True,
            backend=self.backend_name,
            mode="ed25519",
            artifact_path=str(artifact_path),
            signature_path=str(signature_path),
            artifact_sha256=digest,
            message="Artifact signed with local Ed25519 key",
        )

    def verify(self, artifact_path: Path, signature_path: Path) -> SignatureResult:
        err = _validate_regular_path(artifact_path, must_exist=True) or _validate_regular_path(
            signature_path, must_exist=True
        )
        if err:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode="ed25519",
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=err,
            )

        try:
            digest = compute_artifact_sha256(artifact_path)
            pub = self._load_public_key()
            raw_text = signature_path.read_text(encoding="utf-8")
            envelope = json.loads(raw_text)
            if not isinstance(envelope, dict):
                raise ValueError("Signature envelope must be a JSON object")
            if envelope.get("algorithm") != "ed25519-sha256":
                raise ValueError("Unsupported signature algorithm")
            sig_sha = str(envelope.get("sha256", ""))
            sig_b64 = str(envelope.get("signature_b64", ""))
            if sig_sha != digest:
                raise ValueError("Signature SHA-256 does not match artifact (tampered or replayed signature)")
            sig_bytes = base64.b64decode(sig_b64.encode("ascii"), validate=True)
            if len(sig_bytes) != 64:
                raise ValueError("Malformed Ed25519 signature length")
            pub.verify(sig_bytes, self._signed_message(digest))
        except (ArtifactHashError, ValueError, UnicodeDecodeError, json.JSONDecodeError, InvalidSignature) as exc:
            return SignatureResult(
                ok=False,
                verified=False,
                backend=self.backend_name,
                mode="ed25519",
                artifact_path=str(artifact_path),
                signature_path=str(signature_path),
                message=f"Ed25519 signature verification failed: {exc or 'invalid signature'}",
            )

        return SignatureResult(
            ok=True,
            verified=True,
            backend=self.backend_name,
            mode="ed25519",
            artifact_path=str(artifact_path),
            signature_path=str(signature_path),
            artifact_sha256=digest,
            message="Ed25519 signature verified",
        )
