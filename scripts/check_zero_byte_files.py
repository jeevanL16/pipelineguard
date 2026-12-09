"""Fail if any tracked Python file (other than py.typed or empty __init__.py) is zero bytes."""

from __future__ import annotations

import subprocess  # nosec B404
import sys
from pathlib import Path


def find_zero_byte_python_files(repo_root: Path) -> list[str]:
    """Return relative paths of tracked .py files whose working-tree size is zero bytes."""
    proc = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(repo_root), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    violations: list[str] = []
    for raw_entry in proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        rel_path = raw_entry.decode("utf-8", errors="surrogateescape")
        path_obj = Path(rel_path)
        if path_obj.name == "py.typed" or path_obj.name == "__init__.py":
            continue
        if path_obj.suffix != ".py":
            continue
        full_path = repo_root / path_obj
        if full_path.is_file() and full_path.stat().st_size == 0:
            violations.append(rel_path)
    return sorted(violations)


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    offenders = find_zero_byte_python_files(repo_root)
    if offenders:
        print("ERROR: Unexpected zero-byte tracked Python file(s) detected:", file=sys.stderr)
        for item in offenders:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("OK: Zero unexpected zero-byte tracked Python files found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
