#!/usr/bin/env bash
# Run Linux-only / previously skipped Windows tests on Kali/Ubuntu and write docs/linux_verification.md.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

OUTPUT_DOC="$REPO_ROOT/docs/linux_verification.md"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ ! -x "$(command -v "$PYTHON_BIN" || true)" ]]; then
  echo "ERROR: Python interpreter '$PYTHON_BIN' not found." >&2
  exit 2
fi

OS_NAME="$(uname -s)"
if [[ "$OS_NAME" != "Linux" ]]; then
  echo "ERROR: scripts/verify_linux.sh is intended for Linux (detected: $OS_NAME)." >&2
  exit 2
fi

UID_VAL="$(id -u)"
ROOT_WARNING=""
if [[ "$UID_VAL" -eq 0 ]]; then
  ROOT_WARNING="WARNING: Running as root (uid=0); POSIX chmod 000 permission test will skip."
  echo "$ROOT_WARNING" >&2
fi

if ! command -v gitleaks >/dev/null 2>&1; then
  echo "ERROR: gitleaks binary is not installed on PATH. See docs/gitleaks_and_linux_verification.md." >&2
  exit 2
fi

GITLEAKS_VER="$(gitleaks version 2>&1 | head -n 1 || true)"
PY_VER="$("$PYTHON_BIN" --version 2>&1)"
HOST_DESC="$(uname -srmo)"
RUN_UTC="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

run_capture() {
  local name="$1"
  shift
  local log_file="$TMP_DIR/${name}.log"
  local status=0
  "$@" >"$log_file" 2>&1 || status=$?
  echo "$status" >"$TMP_DIR/${name}.exit"
  return 0
}

echo "[1/6] Running Gitleaks CLI tests (security/secrets/tests/test_scanner.py)..."
run_capture "gitleaks_cli" "$PYTHON_BIN" -m pytest -rs -v security/secrets/tests/test_scanner.py --no-cov

echo "[2/6] Running POSIX permission test (test_unreadable_file_raises)..."
run_capture "posix_perm" "$PYTHON_BIN" -m pytest -rs -v security/artifacts/tests/test_artifact_hashing.py -k test_unreadable_file_raises --no-cov

echo "[3/6] Running full secrets test suite..."
run_capture "secrets_all" "$PYTHON_BIN" -m pytest -rs -q security/secrets/tests --no-cov

echo "[4/6] Running full artifacts test suite..."
run_capture "artifacts_all" "$PYTHON_BIN" -m pytest -rs -q security/artifacts/tests --no-cov

echo "[5/6] Running backend test suite..."
run_capture "backend_all" "$PYTHON_BIN" -m pytest -rs -q backend/tests --no-cov -o "pythonpath=backend ."

echo "[6/6] Running workflow quality gate (scripts/check.sh)..."
run_capture "workflow_gate" bash "$REPO_ROOT/scripts/check.sh"

exit_of() {
  cat "$TMP_DIR/${1}.exit"
}

summary_tail() {
  tail -n 15 "$TMP_DIR/${1}.log"
}

SKIPS_DETECTED=0
if grep -E "SKIPPED|[0-9]+ skipped" "$TMP_DIR/gitleaks_cli.log" "$TMP_DIR/posix_perm.log" >/dev/null 2>&1; then
  SKIPS_DETECTED=1
fi

{
  echo "# Linux Verification Results (Kali / Ubuntu)"
  echo ""
  echo "- **Executed At:** $RUN_UTC"
  echo "- **Kernel / Arch:** \`$HOST_DESC\`"
  echo "- **User UID:** \`$UID_VAL\`"
  echo "- **Python:** \`$PY_VER\`"
  echo "- **Gitleaks:** \`$GITLEAKS_VER\`"
  if [[ -n "$ROOT_WARNING" ]]; then
    echo "- **Privilege Note:** $ROOT_WARNING"
  fi
  echo ""
  echo "## Suite Summary"
  echo ""
  echo "| Target | Exit Code | Notes |"
  echo "|---|---|---|"
  echo "| \`security/secrets/tests/test_scanner.py\` (Gitleaks CLI) | \`$(exit_of gitleaks_cli)\` | Live Gitleaks tests previously skipped on Windows |"
  echo "| \`test_unreadable_file_raises\` (POSIX \`chmod 000\`) | \`$(exit_of posix_perm)\` | POSIX permission test skipped on Windows / root |"
  echo "| \`security/secrets/tests\` (Full Suite) | \`$(exit_of secrets_all)\` | All offline + live Gitleaks tests |"
  echo "| \`security/artifacts/tests\` (Full Suite) | \`$(exit_of artifacts_all)\` | All hashing + POSIX permission tests |"
  echo "| \`backend/tests\` (Full Suite) | \`$(exit_of backend_all)\` | FastAPI auth, security, DB rollback, notifications |"
  echo "| \`scripts/check.sh\` (Workflow Quality Gate) | \`$(exit_of workflow_gate)\` | Ruff, Mypy --strict, Bandit, Pip-audit, Pytest (>=90% cov) |"
  echo ""
  echo "## Detailed Output Tails"
  echo ""
  echo "### 1. Live Gitleaks CLI Tests"
  echo '```text'
  summary_tail gitleaks_cli
  echo '```'
  echo ""
  echo "### 2. POSIX Unreadable File Permission Test"
  echo '```text'
  summary_tail posix_perm
  echo '```'
  echo ""
  echo "### 3. Full Secrets, Artifacts & Backend Summaries"
  echo '```text'
  echo "--- secrets ---"
  summary_tail secrets_all
  echo "--- artifacts ---"
  summary_tail artifacts_all
  echo "--- backend ---"
  summary_tail backend_all
  echo '```'
  echo ""
  echo "### 4. Workflow Quality Gate Summary"
  echo '```text'
  summary_tail workflow_gate
  echo '```'
} >"$OUTPUT_DOC"

echo "Wrote Linux verification report to $OUTPUT_DOC"

OVERALL=0
for step in gitleaks_cli posix_perm secrets_all artifacts_all backend_all workflow_gate; do
  if [[ "$(exit_of "$step")" -ne 0 ]]; then
    OVERALL=1
  fi
done

if [[ "$SKIPS_DETECTED" -ne 0 ]]; then
  echo "ERROR: One or more target tests still skipped on Linux (see $OUTPUT_DOC)." >&2
  OVERALL=1
fi

exit "$OVERALL"
