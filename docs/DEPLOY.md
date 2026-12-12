# PipelineGuard Production Deployment Guide

This runbook documents production deployment requirements derived directly from [`backend/app/config.py`](file:///d:/pipelineguard/backend/app/config.py), [`deploy/docker/`](file:///d:/pipelineguard/deploy/docker/), and [`backend/app/migrate.py`](file:///d:/pipelineguard/backend/app/migrate.py).

PipelineGuard **refuses to start** when `PIPELINEGUARD_ENV=production` and any mandatory security invariant is violated.

---

## 1. Required & Recommended Production Environment Variables (`backend/app/config.py`)

### 1.1 Mandatory Production Variables (Startup Fails Closed If Violated)

| Variable | Required Value / Constraint | Failure Condition Refused at Startup |
|---|---|---|
| `PIPELINEGUARD_ENV` | `"production"` | Any value outside `{"development", "production"}` |
| `DATABASE_URL` | Persistent PostgreSQL URL (`postgresql+psycopg2://user:pass@host:5432/db`) | Empty value (never deploy containers with ephemeral local SQLite) |
| `PIPELINEGUARD_ALLOWED_HOSTS` | Explicit comma-separated hostnames (e.g. `guard.example.com,backend`) | Empty list or wildcard (`*`) |
| `PIPELINEGUARD_ALLOWED_ORIGINS` | Explicit comma-separated HTTPS origins (e.g. `https://guard.example.com`) | Empty list, non-HTTPS (`http://`), path/userinfo, or wildcard (`*`) |
| `PIPELINEGUARD_DASHBOARD_USERNAME` | Operator account username (`1..100` chars) | Empty or `> 100` chars |
| `PIPELINEGUARD_DASHBOARD_PASSWORD_HASH` | Argon2id password hash (`$argon2id$...`) | Empty or non-Argon2id hash |
| `PIPELINEGUARD_JWT_SECRET` | Random secret (`>= 32` bytes), distinct from scanner token | Empty, `< 32` bytes, equal to scanner token, or default (`pipelineguard_secret_*`, `changeme`, etc.) |
| `PIPELINEGUARD_SCANNER_API_TOKEN` | Random bearer token (`>= 32` bytes), distinct from JWT secret | Empty, `< 32` bytes, equal to JWT secret, or default (`pipelineguard_scanner_*`, `changeme`, etc.) |
| `PIPELINEGUARD_LOOPBACK_ACCESS` | `"false"` *(must be false or unset)* | `"true"` in production |
| `PIPELINEGUARD_DEMO_MODE` | `"false"` *(must be false or unset)* | `"true"` in production |
| `PIPELINEGUARD_COOKIE_SECURE` | `"true"` *(defaults to `"true"` in production)* | `"false"` in production |

### 1.2 GitHub Scanning Token (Strongly Recommended)

| Variable | Recommended Setting | Purpose |
|---|---|---|
| `GITHUB_TOKEN` *(or var configured by `PIPELINEGUARD_GITHUB_PROXY_TOKEN_ENV`)* | Fine-grained read-only GitHub PAT (`Contents: Read-only`, `Metadata: Read-only`) | Raises GitHub REST limit from **60 req/hr** (unauthenticated) to **5,000 req/hr** and enables scanning authorized private repositories without hitting HTTP `429` during `"Scan all pipelines"`. |

**How to create a minimal-privilege GitHub token:**
1. Open GitHub **Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens**.
2. Set **Repository access** to *All repositories* or selected repositories only.
3. Grant strictly **Repository permissions -> Contents: Read-only** and **Metadata: Read-only** (no write permissions).
4. Provide the generated PAT only in the server runtime secret store as `GITHUB_TOKEN` (never bake it into images or frontend builds).

### 1.3 Optional Feature Flags (Keep OFF Unless Explicitly Required)

| Variable | Default (Production) | Scope |
|---|---|---|
| `PIPELINEGUARD_ACCESS_ENABLED` | `"false"` | Phase C RBAC `AccessControlMiddleware` |
| `PIPELINEGUARD_RESPONSE_ENABLED` | `"false"` | Phase B Incident Response actions (`dry_run=true` default) |
| `PIPELINEGUARD_JIT_ENABLED` | `"false"` (policy) | Phase C JIT role grants |
| `PIPELINEGUARD_MFA_ENABLED` | `"false"` (policy) | Phase C TOTP MFA enforcement |
| `PIPELINEGUARD_INGEST_SCAN_ENABLED` | `"false"` | Phase E `LogEnvScanner` on `POST /api/events` |
| `PIPELINEGUARD_GITHUB_PROXY_ENABLED` | `"false"` | Backend `/api/integrations/github/repository` proxy |
| `PIPELINEGUARD_METRICS_ENABLED` | `"false"` | Prometheus `/metrics` endpoint (requires `PIPELINEGUARD_METRICS_TOKEN`) |
| `PIPELINEGUARD_JSON_LOGGING` | `"false"` | Redacted structured JSON log formatter |
| `PIPELINEGUARD_SCAN_ON_CONNECT` | `"true"` | Automatically queue bounded in-memory scan upon `POST /api/pipelines` |
| `PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS` | `"0.35"` | Sequential inter-repository pause (`>= 0`) for `"Scan all pipelines"` |
| `PIPELINEGUARD_SCAN_RATE_LIMIT` | `"20"` | Per-minute limit on manual single-pipeline scan triggers |

---

## 2. Database & Migration Procedure

1. **Generate credentials & Argon2id password hash** (never reuse example secrets):
   ```bash
   python -c "import secrets; print('JWT=', secrets.token_urlsafe(32)); print('SCANNER=', secrets.token_urlsafe(32))"
   python -c "from getpass import getpass; from backend.app.auth import hash_password; print(hash_password(getpass()))"
   ```
2. **Provision PostgreSQL 16** (managed instance or Compose `postgres` service; never ephemeral container-local SQLite).
3. **Run idempotent schema upgrade before starting worker traffic:**
   ```bash
   python -m backend.app.migrate upgrade --database-url "$DATABASE_URL" --json
   ```
   *(App startup `ensure_g1_schema_preflight()` also verifies G1/R2 additive columns exist and runs `recover_stale_pipeline_scans()` so interrupted `queued`/`running` scans fail closed cleanly.)*

---

## 3. Container Build, Healthchecks & Smoke Verification

- **Build images from the pinned release commit:**
  ```bash
  docker build -f deploy/docker/Dockerfile.backend -t pipelineguard-backend:release .
  docker build -f deploy/docker/Dockerfile.dashboard -t pipelineguard-dashboard:release .
  ```
- **Deploy with Docker Compose** (copy [`deploy/docker/.env.example`](file:///d:/pipelineguard/deploy/docker/.env.example) -> `.env`, set all mandatory secrets + `GITHUB_TOKEN`):
  ```bash
  docker compose -f deploy/docker/docker-compose.yml up -d
  ```
- **Healthcheck Endpoints:**
  - Backend API readiness: `GET http://127.0.0.1:8000/api/health` -> `{"status": "healthy", "service": "pipelineguard-api"}`
  - Dashboard Nginx edge: `GET http://127.0.0.1:8080/healthz` -> `200 ok`
- **Verify zero stale/demo rows:** Confirm `GET /api/pipelines` returns `[]` on a fresh database (demo mode off) until real repositories are connected and scanned.

---

## 4. Rollback Procedure

1. **Application Rollback:** Stop or redeploy the previous known-good container tag (e.g. `docker compose up -d` pointing at prior image digests / Git tag). Because all schema changes in G1 + R2 are additive and nullable, older code versions remain compatible with newly added columns.
2. **Schema Downgrade (Only If Required):** Inspect affected row counts before dropping additive tables/columns (`downgrade` requires explicit `--yes`):
   ```bash
   python -m backend.app.migrate downgrade --yes --database-url "$DATABASE_URL" --json
   ```
3. **Post-Rollback Checks:** Verify `GET /api/health`, check `pipelineguard.audit` logs, and confirm operator login + existing `GET /api/events` responses succeed cleanly.
