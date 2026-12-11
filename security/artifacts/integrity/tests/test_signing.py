"""Tests for D1 Signer backends: CosignSigner (fake binary on PATH) and LocalEd25519Signer."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from security.artifacts.integrity.config import (
    ArtifactIntegrityConfigError,
    CosignConfig,
    Ed25519Config,
    load_integrity_config_file,
    validate_integrity_config,
)
from security.artifacts.integrity.hashing_bridge import compute_artifact_sha256
from security.artifacts.integrity.signing import CosignSigner, LocalEd25519Signer


def _write_fake_cosign(bin_dir: Path) -> None:
    """Install a cross-platform fake cosign executable on bin_dir for subprocess tests."""
    helper = bin_dir / "fake_cosign_impl.py"
    helper.write_text(
        "\n".join(
            [
                "import hashlib, json, sys",
                "from pathlib import Path",
                "args = sys.argv[1:]",
                "cmd = args[0] if args else ''",
                "def val(flag):",
                "    i = args.index(flag)",
                "    return args[i + 1]",
                "art = Path(args[args.index('--') + 1])",
                "digest = hashlib.sha256(art.read_bytes()).hexdigest()",
                "if cmd == 'sign-blob':",
                "    sig = Path(val('--output-signature'))",
                "    mode_val = val('--key') if '--key' in args else 'keyless'",
                "    sig.write_text(json.dumps({'sha256': digest, 'mode': mode_val}), encoding='utf-8')",
                "    sys.exit(0)",
                "if cmd == 'verify-blob':",
                "    sig = Path(val('--signature'))",
                "    try:",
                "        data = json.loads(sig.read_text(encoding='utf-8'))",
                "    except Exception:",
                "        sys.stderr.write('malformed sig\\n'); sys.exit(1)",
                "    if data.get('sha256') != digest:",
                "        sys.stderr.write('digest mismatch\\n'); sys.exit(1)",
                "    if '--certificate-identity' in args:",
                "        if val('--certificate-identity') != 'ci@example.org' or val('--certificate-oidc-issuer') != 'https://issuer.example.org':",
                "            sys.stderr.write('identity/issuer mismatch\\n'); sys.exit(1)",
                "    elif '--key' in args:",
                "        if data.get('mode') != val('--key'):",
                "            sys.stderr.write('wrong key\\n'); sys.exit(1)",
                "    sys.exit(0)",
                "sys.exit(2)",
            ]
        ),
        encoding="utf-8",
    )
    if sys.platform == "win32":
        wrapper = bin_dir / "cosign.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{helper}" %*\r\n', encoding="utf-8")
    else:
        wrapper = bin_dir / "cosign"
        wrapper.write_text(f'#!/usr/bin/env sh\nexec "{sys.executable}" "{helper}" "$@"\n', encoding="utf-8")
        os.chmod(wrapper, 0o755)


def _generate_ed25519_pair(tmp_path: Path, name: str = "id") -> tuple[Path, Path]:
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    pub_pem = pub.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    priv_path = tmp_path / f"{name}_priv.pem"
    pub_path = tmp_path / f"{name}_pub.pem"
    priv_path.write_bytes(priv_pem)
    if os.name == "posix":
        os.chmod(priv_path, 0o600)
    pub_path.write_bytes(pub_pem)
    return priv_path, pub_path


def test_example_config_off_by_default_and_flag_off_hashing_equivalence(tmp_path: Path) -> None:
    cfg = load_integrity_config_file(Path("security/artifacts/integrity/artifact_policy.example.yml"))
    assert cfg.enabled is False
    assert cfg.cosign.enabled is False
    assert cfg.ed25519.enabled is False
    assert cfg.provenance.enabled is False
    assert all(not r.enabled for r in cfg.registries.values())

    with pytest.raises(ArtifactIntegrityConfigError):
        validate_integrity_config({"unknown_key": 1})

    art = tmp_path / "pkg.tar.gz"
    art.write_bytes(b"hello pipelineguard artifact bytes")
    # Flag-off digest matches raw artifact_hashing.calculate_sha256 identically
    assert compute_artifact_sha256(art) == hashlib.sha256(b"hello pipelineguard artifact bytes").hexdigest()


def test_ed25519_sign_verify_tamper_wrong_key_replay_and_garbage(tmp_path: Path) -> None:
    priv_a, pub_a = _generate_ed25519_pair(tmp_path, "a")
    _priv_b, pub_b = _generate_ed25519_pair(tmp_path, "b")

    art1 = tmp_path / "release-1.bin"
    art1.write_bytes(b"authentic release v1")
    art2 = tmp_path / "release-2.bin"
    art2.write_bytes(b"different artifact v2")
    sig1 = tmp_path / "release-1.bin.sig"

    signer_a = LocalEd25519Signer(
        Ed25519Config(enabled=True, private_key_path=str(priv_a), public_key_path=str(pub_a))
    )
    signer_wrong_pub = LocalEd25519Signer(
        Ed25519Config(enabled=True, private_key_path=str(priv_a), public_key_path=str(pub_b))
    )

    signed = signer_a.sign(art1, sig1)
    assert signed.ok and signed.verified
    assert signer_a.verify(art1, sig1).verified is True

    # 1. Wrong key rejected
    assert signer_wrong_pub.verify(art1, sig1).verified is False
    # 2. Replayed signature for a different artifact rejected
    assert signer_a.verify(art2, sig1).verified is False
    # 3. Missing signature rejected
    assert signer_a.verify(art1, tmp_path / "missing.sig").verified is False
    # 4. Garbage / truncated signature rejected
    garbage_sig = tmp_path / "garbage.sig"
    garbage_sig.write_text("not-json-at-all", encoding="utf-8")
    assert signer_a.verify(art1, garbage_sig).verified is False
    trunc_sig = tmp_path / "trunc.sig"
    trunc_sig.write_text(sig1.read_text(encoding="utf-8")[:20], encoding="utf-8")
    assert signer_a.verify(art1, trunc_sig).verified is False
    # 5. Tamper artifact after signing rejected
    art1.write_bytes(b"tampered release v1")
    assert signer_a.verify(art1, sig1).verified is False


def test_ed25519_posix_permission_and_env_key_loading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    priv, pub = _generate_ed25519_pair(tmp_path, "envkey")
    art = tmp_path / "app.whl"
    art.write_bytes(b"wheel bytes")
    sig = tmp_path / "app.whl.sig"

    monkeypatch.setenv("PG_ED_PRIV", priv.read_text(encoding="utf-8"))
    monkeypatch.setenv("PG_ED_PUB", pub.read_text(encoding="utf-8"))
    signer_env = LocalEd25519Signer(
        Ed25519Config(enabled=True, private_key_env_var="PG_ED_PRIV", public_key_env_var="PG_ED_PUB")
    )
    assert signer_env.sign(art, sig).verified is True
    assert signer_env.verify(art, sig).verified is True

    # Simulate permissive POSIX mode on private key file cross-platform
    real_stat = Path.stat

    class _FakeStat:
        st_mode = 0o100644

    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(
        Path,
        "stat",
        lambda self, *a, **kw: _FakeStat() if self == priv else real_stat(self, *a, **kw),
    )
    signer_file = LocalEd25519Signer(
        Ed25519Config(enabled=True, private_key_path=str(priv), public_key_path=str(pub))
    )
    res = signer_file.sign(art, tmp_path / "blocked.sig")
    assert res.ok is False and "permissive" in res.message.lower()


def test_cosign_signer_fake_binary_keyless_keyed_missing_and_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_fake_cosign(bin_dir)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    art = tmp_path / "bundle.tar.gz"
    art.write_bytes(b"archive content")
    sig = tmp_path / "bundle.tar.gz.sig"

    # Keyless sign + verify with matching identity & issuer
    keyless = CosignSigner(
        CosignConfig(
            enabled=True,
            binary_path="cosign",
            mode="keyless",
            expected_identity="ci@example.org",
            oidc_issuer="https://issuer.example.org",
        )
    )
    assert keyless.sign(art, sig).verified is True
    assert keyless.verify(art, sig).verified is True

    # Keyless verify without identity/issuer refuses to verify
    no_id = CosignSigner(CosignConfig(enabled=True, binary_path="cosign", mode="keyless"))
    assert no_id.verify(art, sig).verified is False

    # Wrong identity fails closed
    wrong_id = CosignSigner(
        CosignConfig(
            enabled=True,
            binary_path="cosign",
            mode="keyless",
            expected_identity="attacker@evil.org",
            oidc_issuer="https://issuer.example.org",
        )
    )
    assert wrong_id.verify(art, sig).verified is False

    # Keyed mode: right key passes, wrong key fails
    keyed_ok = CosignSigner(CosignConfig(enabled=True, binary_path="cosign", mode="keyed", key_ref="k1.pub"))
    keyed_bad = CosignSigner(CosignConfig(enabled=True, binary_path="cosign", mode="keyed", key_ref="k2.pub"))
    sig_k = tmp_path / "bundle_keyed.sig"
    assert keyed_ok.sign(art, sig_k).verified is True
    assert keyed_ok.verify(art, sig_k).verified is True
    assert keyed_bad.verify(art, sig_k).verified is False

    # Cosign not installed on PATH fails closed
    missing_bin = CosignSigner(
        CosignConfig(
            enabled=True,
            binary_path="cosign-does-not-exist",
            mode="keyless",
            expected_identity="ci@example.org",
            oidc_issuer="https://issuer.example.org",
        )
    )
    res_missing = missing_bin.verify(art, sig)
    assert res_missing.verified is False and "not found" in res_missing.message.lower()

    # Subprocess timeout fails closed
    def fake_timeout(*_args: object, **_kwargs: object) -> object:
        raise subprocess.TimeoutExpired(cmd=["cosign"], timeout=1.0)

    monkeypatch.setattr(subprocess, "run", fake_timeout)
    res_to = keyless.verify(art, sig)
    assert res_to.verified is False and "timed out" in res_to.message.lower()


@pytest.mark.skipif(
    os.getenv("PIPELINEGUARD_TEST_LIVE_COSIGN") != "1",
    reason="Optional live cosign CLI keyed integration test (runs in CI cosign-integration job)",
)
def test_optional_live_cosign_keyed_sign_verify_and_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSIGN_PASSWORD", "")
    monkeypatch.chdir(tmp_path)
    subprocess.run(["cosign", "generate-key-pair"], check=True)  # noqa: S603,S607

    priv_key = tmp_path / "cosign.key"
    pub_key = tmp_path / "cosign.pub"
    assert priv_key.is_file() and pub_key.is_file()

    art = tmp_path / "release-ci.bin"
    art.write_bytes(b"pipelineguard-live-cosign-smoke-payload")
    sig = tmp_path / "release-ci.bin.sig"

    signer = CosignSigner(
        CosignConfig(enabled=True, binary_path="cosign", mode="keyed", key_ref=str(priv_key))
    )
    signed = signer.sign(art, sig)
    assert signed.ok is True and signed.verified is True, signed.message

    verifier = CosignSigner(
        CosignConfig(enabled=True, binary_path="cosign", mode="keyed", key_ref=str(pub_key))
    )
    verified = verifier.verify(art, sig)
    assert verified.ok is True and verified.verified is True, verified.message

    art.write_bytes(b"pipelineguard-tampered-payload")
    tampered = verifier.verify(art, sig)
    assert tampered.verified is False
