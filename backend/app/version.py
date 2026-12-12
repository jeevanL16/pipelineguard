"""Application build version and commit metadata helpers."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


@lru_cache(maxsize=1)
def read_app_version() -> str:
    """Return the package version declared in pyproject.toml."""
    try:
        text = PYPROJECT.read_text(encoding="utf-8")
    except OSError:
        return "1.0.0"
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    return match.group(1) if match else "1.0.0"


@lru_cache(maxsize=1)
def read_commit_sha() -> str:
    """Return configured commit SHA or resolve .git/HEAD cleanly without subprocesses."""
    for env_name in ("PIPELINEGUARD_COMMIT_SHA", "GIT_COMMIT_SHA"):
        val = os.getenv(env_name, "").strip()
        if val:
            return val[:40]
    try:
        git_dir = PYPROJECT.parent / ".git"
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        sha = head
        if head.startswith("ref: "):
            ref_path = git_dir / head[5:].strip()
            if ref_path.is_file():
                sha = ref_path.read_text(encoding="utf-8").strip()
            else:
                packed = git_dir / "packed-refs"
                if packed.is_file():
                    target_ref = head[5:].strip()
                    for line in packed.read_text(encoding="utf-8").splitlines():
                        if line.endswith(f" {target_ref}"):
                            sha = line.split(" ", 1)[0].strip()
                            break
        if sha and all(c in "0123456789abcdefABCDEF" for c in sha):
            return sha[:12]
    except OSError:
        pass
    return "unknown"
