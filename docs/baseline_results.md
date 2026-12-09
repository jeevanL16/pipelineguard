# PipelineGuard Baseline Verification Results

**Recorded Date:** 2026-12-09 (16:54 IST)  
**Branch:** `feat/blueprint-completion` (branched from local `main` at `531808c`)  
**Upstream Tracking Reference (`main` vs remote):** `origin/main` is at `37ecbff` (local `main` sits 6 commits ahead at `531808c`)  
**Host Environment:** Windows 11 (`win32`), Python `3.11.9`, Node.js / Vite `8.4.2`

> This file records the exact pre-change baseline before starting Phase A–H on branch `feat/blueprint-completion`. Every later phase must keep all passing baseline gates green without regressing pre-existing suites or lints.

---

## 1. Local External CLI & Package Inventory

| Tool / Binary | Availability on Baseline Host | Version / Path |
|---|---|---|
| `ruff` | Installed | `0.16.9` (`Python311\Scripts\ruff.exe`) |
| `mypy` | Installed | `2.3.1` (`Python311\Scripts\mypy.exe`) |
| `bandit` | Installed | `1.9.4` (`Python311\Scripts\bandit.exe`) |
| `pip-audit` | Installed | `2.10.1` |
| `pytest` / `pytest-cov` | Installed | `9.1.1` / `7.1.0` |
| `cryptography` / `alembic` / `psycopg2-binary` | Installed | `49.0.0` / `1.20.0` / `2.9.13` |
| `gitleaks` | **Not installed on `PATH`** | Causes 12 integration tests in `security/secrets/tests` to skip |
| `cosign` | **Not installed on `PATH`** | Not available locally |
| `docker` | **Not installed on `PATH`** | Not available locally |
| `psql` (PostgreSQL CLI) | **Not installed on `PATH`** | No local PostgreSQL binary on `PATH` |

---

## 2. Test Suites Baseline

| Suite | Command | Exit Code | Result | Notes |
|---|---|---|---|---|
| **Workflow Security (`pytest`)** | `python -m pytest security/workflow/tests -q` | `0` | **383 passed** (40.84s) | `98.48%` coverage (`>= 90.0%` gate satisfied) |
| **Workflow Dogfood Self-Scan** | `python -m security.workflow scan .github/workflows --fail-on warn` | `0` | **0 findings** across 1 workflow | `.github/workflows/pipelineguard-ci.yml` clean |
| **Secrets Security (`pytest`)** | `python -m pytest -rs -q security/secrets/tests --no-cov` | `0` | **23 passed, 12 skipped** (0.49s) | Skips in `security/secrets/tests/test_scanner.py`: `gitleaks is not installed on PATH` |
| **Artifacts Security (`pytest`)** | `python -m pytest -rs -q security/artifacts/tests --no-cov` | `0` | **69 passed, 1 skipped** (1.02s) | Skip in `security/artifacts/tests/test_artifact_hashing.py:138`: `permission checks are not enforced for root / non-POSIX` |
| **Backend API (`pytest`)** | `python -m pytest -rs -q backend/tests --no-cov -o "pythonpath=backend ."` | `0` | **12 passed** (2.43s) | Covers `test_api_security.py`, `test_database_rollback.py`, `test_slack_notifications.py` |
| **Dashboard Unit Tests (`vitest`)** | `npm test -- --run` (in `dashboard/`) | `0` | **5 test files / 14 passed** (1.27s) | Covers `iso` modules and `findings/utils.test.ts` |

---

## 3. Lints, Type Checks, Security Audits & Frontend Build

### 3.1 Clean Baseline Gates (`Exit 0`)

| Check | Command | Exit Code | Result |
|---|---|---|---|
| **Ruff (`security/workflow`)** | `ruff check security/workflow` | `0` | All checks passed |
| **Mypy Strict (`security.workflow`)** | `python -m mypy --strict -p security.workflow` | `0` | No issues found |
| **Bandit (`security/workflow`)** | `bandit -q -r security/workflow -x security/workflow/tests` | `0` | 0 issues |
| **Bandit (`backend`)** | `bandit -q -r backend -x backend/tests` | `0` | 0 issues |
| **Pip-Audit (`security/workflow`)** | `pip-audit -r security/workflow/requirements.txt --disable-pip --no-deps` | `0` | No known vulnerabilities found |
| **Dashboard ESLint** | `npm run lint` (in `dashboard/`) | `0` | Clean |
| **Dashboard TypeScript** | `npx tsc --noEmit` (in `dashboard/`) | `0` | Clean |
| **Dashboard Production Build** | `npm run build` (in `dashboard/`) | `0` | 2858 modules transformed, built in 1.35s |

### 3.2 Pre-Existing Cross-Module Findings Outside `security/workflow/` (Untouched Code Baseline)

> Recorded strictly so pre-existing style/typing/bandit items in legacy modules are distinguished from any new modules introduced on `feat/blueprint-completion`. Every newly created Python module on `feat/blueprint-completion` must independently pass `ruff check`, `mypy --strict`, and `bandit` with exit code `0`.

| Check | Command | Exit Code | Pre-Existing Baseline Count |
|---|---|---|---|
| **Ruff (`security` all)** | `ruff check security` | `1` | `19` pre-existing lint errors in `security/artifacts/` & `security/secrets/` |
| **Ruff (`backend` all)** | `ruff check backend` | `1` | `8` pre-existing lint errors in `backend/` |
| **Mypy Strict (`security` all)** | `python -m mypy --strict security` | `1` | `193` errors across `18` files (70 checked; all outside `security.workflow`) |
| **Mypy Strict (`backend` all)** | `python -m mypy --strict backend` | `1` | `75` errors across `19` files (30 checked) |
| **Bandit (`security` all)** | `bandit -q -r security -x security/workflow/tests,security/secrets/tests,security/artifacts/tests` | `1` | `7` Low findings (`B404`, `B607`, `B603`, `B105` in `security/artifacts/` & `security/secrets/`); **0 Medium / 0 High** |
