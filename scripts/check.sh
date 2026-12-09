#!/usr/bin/env bash
set -euo pipefail

echo "=========================================================="
echo " PipelineGuard Quality Gate: Member 1 Workflow Security   "
echo "=========================================================="

LINT_PATHS=(
  scripts/check_zero_byte_files.py
  security/workflow
  security/response
  security/access
  security/artifacts/integrity
  security/secrets/protection
)

echo -e "\n[1/5] Running Ruff Linter..."
python3 scripts/check_zero_byte_files.py
ruff check "${LINT_PATHS[@]}"

echo -e "\n[2/5] Running Mypy Strict Type Checking..."
python -m mypy --strict -p security.workflow
python -m mypy --strict scripts/check_zero_byte_files.py security/response security/access security/artifacts/integrity security/secrets/protection

echo -e "\n[3/5] Running Bandit Security Audit..."
bandit -r "${LINT_PATHS[@]}" -x security/workflow/tests,security/response/tests,security/access/tests,security/artifacts/integrity/tests,security/secrets/protection/tests

echo -e "\n[4/5] Running Pip-Audit Supply Chain Vulnerability Scan..."
pip-audit -r security/workflow/requirements.txt --disable-pip --no-deps

echo -e "\n[5/5] Running Pytest Suite with Coverage Gate (>=90%)..."
python -m pytest security/workflow/tests/ -v
python -m pytest security/response/tests security/access/tests security/artifacts/integrity/tests security/secrets/protection/tests -rs -q --no-cov

echo "=========================================================="
echo " ALL QUALITY GATES PASSED CLEANLY!                        "
echo "=========================================================="
