# PipelineGuard Production Deployment Guide

This runbook documents production deployment requirements derived directly from [`backend/app/config.py`](../backend/app/config.py), [`deploy/docker/`](../deploy/docker/), and [`backend/app/migrate.py`](../backend/app/migrate.py).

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

## 2. Build the approved release

Build once from the approved release tag (current release: `v1.1.0`) and record that commit with the image ID or registry digest. Use the combined image so the dashboard, API, and operator session share the same origin and FastAPI serves the existing CSP.

```bash
git clone --branch v1.1.0 --depth 1 https://github.com/jeevanL16/pipelineguard.git && cd pipelineguard
RELEASE=$(git rev-parse --short=12 HEAD)
export PIPELINEGUARD_RELEASE_IMAGE="pipelineguard:${RELEASE}"
docker build --target with-dashboard -f deploy/docker/Dockerfile.backend \
  -t "$PIPELINEGUARD_RELEASE_IMAGE" .
```

Use a database backup and record the previous image or revision before upgrading. Generate distinct JWT and scanner secrets with `secrets.token_urlsafe(32)`. Generate the operator Argon2id hash using `backend.app.auth.hash_password` with a password entered through `getpass`. Keep credentials in a restricted env file or Secret Manager. If the Compose environment file contains an Argon2 hash, single-quote its complete value to preserve the literal dollar signs. Use a URL-safe PostgreSQL password with the Compose template or configure a percent-encoded PostgreSQL URL if the password contains reserved characters.

## 3. Docker Compose and Caddy TLS

1. On a Linux host, point the public DNS record at the host and allow TCP 80 and 443. Install Docker Compose and Caddy. Keep application and database ports private.
2. Copy `deploy/docker/.env.example` to the ignored `deploy/docker/.env`. Fill in the production secrets, set `PIPELINEGUARD_HOSTNAME` to the DNS name, and optionally set the read-only `GITHUB_TOKEN`. Compose validates all services during parsing, so set the required Grafana password in the env file even when starting only the database and API.
3. Bring up and migrate PostgreSQL before serving traffic, then validate production configuration with `scripts/preflight.py`. The backend image tag below must point to the build from section 2.

```bash
pgcompose() {
  docker compose --env-file deploy/docker/.env \
    -f deploy/docker/docker-compose.yml -f deploy/docker/compose.edge.yml "$@"
}
pgcompose up -d --wait postgres
pgcompose run --rm --no-deps backend python scripts/preflight.py --check-db || true
pgcompose run --rm --no-deps backend python -c 'from app.database import engine; from app.integrations import ensure_g1_schema_preflight; from app.migrate import main; ensure_g1_schema_preflight(engine); raise SystemExit(main(["upgrade", "--json"]))'
pgcompose run --rm --no-deps backend python scripts/preflight.py --check-db
pgcompose up -d --no-build --wait backend
curl -fsS http://127.0.0.1:8000/api/health
```

Set the Caddyfile on the host to the following, replacing the hostname. Caddy obtains and renews the certificate and redirects HTTP to HTTPS. See [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https).

```caddyfile
guard.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

```bash
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
curl -fsS https://guard.example.com/api/health
```

## 4. Cloud Run and Cloud SQL

1. Provision a PostgreSQL instance and database, enable backups and point-in-time recovery, and provision Artifact Registry. Use a dedicated runtime service account with `roles/cloudsql.client` and Secret Manager access scoped to the referenced secrets. Give the migration job a database user with schema privileges. Give the service database user the access needed by the running application.
2. Publish the approved combined image to Artifact Registry and set `RELEASE_IMAGE` to its digest URL. Set `REGION`, `SERVICE`, `SERVICE_ACCOUNT`, and `CLOUD_SQL_INSTANCE` (the instance connection name `PROJECT:REGION:INSTANCE`). For the built-in Cloud SQL connector, use a URL like `postgresql+psycopg2://USER:ENCODED_PASSWORD@/pipelineguard?host=/cloudsql/PROJECT:REGION:INSTANCE` as the stored database secret. Private-IP-only database connectivity also requires VPC egress configured for the service and job. [Cloud SQL connection guide](https://docs.cloud.google.com/sql/docs/postgres/connect-run)
3. Deploy and execute the separate migration job using the same image digest. Wait for a successful run before shifting service traffic.

```bash
gcloud run jobs deploy "${SERVICE}-migrate" --region "$REGION" \
  --image "$RELEASE_IMAGE" --service-account "$SERVICE_ACCOUNT" \
  --set-cloudsql-instances "$CLOUD_SQL_INSTANCE" \
  --set-env-vars "PIPELINEGUARD_ENV=development" \
  --set-secrets "DATABASE_URL=pg-migration-db:1" \
  --tasks 1 --max-retries 0 --command python \
  --args='^|^-c|from app.database import engine; from app.integrations import ensure_g1_schema_preflight; from app.migrate import main; ensure_g1_schema_preflight(engine); raise SystemExit(main(["upgrade", "--json"]))'
gcloud run jobs execute "${SERVICE}-migrate" --region "$REGION" --wait
```

4. Set `HOST` to the service's HTTPS hostname without a scheme. For an initial deployment, use a hostname provisioned for the service, or the deterministic Cloud Run service URL for your project and region. On an existing service, obtain the URL with `gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)'`. Replace example Secret Manager version numbers with the approved versions. For an existing service, record its live revision and drain any in-flight scans before changing revisions.

```bash
gcloud run deploy "$SERVICE" --region "$REGION" \
  --image "$RELEASE_IMAGE" --service-account "$SERVICE_ACCOUNT" \
  --port 8000 --execution-environment gen2 --allow-unauthenticated \
  --no-cpu-throttling --min-instances=1 --max-instances=1 \
  --set-cloudsql-instances "$CLOUD_SQL_INSTANCE" \
  --set-env-vars "PIPELINEGUARD_ENV=production,PIPELINEGUARD_SERVE_DASHBOARD=true,PIPELINEGUARD_ALLOWED_HOSTS=$HOST,PIPELINEGUARD_ALLOWED_ORIGINS=https://$HOST,PIPELINEGUARD_DASHBOARD_USERNAME=operator" \
  --set-secrets "DATABASE_URL=pg-service-db:1,PIPELINEGUARD_DASHBOARD_PASSWORD_HASH=pg-password-hash:1,PIPELINEGUARD_JWT_SECRET=pg-jwt:1,PIPELINEGUARD_SCANNER_API_TOKEN=pg-scanner:1,GITHUB_TOKEN=pg-github:1"
```

Omit the `GITHUB_TOKEN` binding if unused. Public ingress serves the landing page and sign-in. The app requires an operator session for the console API. Instance-based CPU allocation allows in-process scan work to continue after the HTTP response. Keep traffic on one revision because the scan queue lives in memory. A process restart can still interrupt scans. Review failed scans after a rollout and retry from the console. [Cloud Run deploy reference](https://docs.cloud.google.com/sdk/gcloud/reference/run/deploy)

## 5. Acceptance smoke

Run from a trusted host against the actual HTTPS origin with an operator account. For a quick single-origin API + auth + scoping check (without external GitHub calls), run:

```bash
PG_SMOKE_PASSWORD="..." PG_SMOKE_SCANNER_TOKEN="..." python scripts/smoke_test.py --base-url https://guard.example.com
```

For full real GitHub repository scanning acceptance, choose two public repositories with supported CI files and different expected scan findings. This example uses `main` for each repository. Use `--branch-a` and `--branch-b` if their default branch names differ.

```bash
python scripts/smoke_deploy.py https://guard.example.com actions/checkout actions/setup-node
```

The script checks health, unauthenticated HTTP 401, operator cookie login, connecting repositories, completion of a SHA-pinned scan for each, and different rule and source-location signatures. It deletes the connections it created. The password prompt avoids putting credentials on the command line. In automation, inject `PG_SMOKE_PASSWORD` from a secret store and set `PG_SMOKE_USERNAME` if the operator account differs.

## 6. Backups, Monitoring & Alerting

1. **PostgreSQL backup & restore drill (run pre-upgrade and nightly via cron/Cloud SQL automated backups):**

```bash
pg_dump -Fc --no-owner --no-acl "$DATABASE_URL" > "pipelineguard_$(date -u +%Y%m%dT%H%M%SZ).dump"
# Restore into an isolated scratch database to verify integrity regularly:
pg_restore --clean --if-exists --no-owner --no-acl -d "$SCRATCH_DATABASE_URL" pipelineguard_*.dump
```

2. **Monitoring & log shipping:** Enable Prometheus metrics only with a strong secret (`PIPELINEGUARD_METRICS_ENABLED=true`, `PIPELINEGUARD_METRICS_TOKEN=...`), scrape `/metrics` with `Authorization: Bearer <token>`, enable redacted JSON stdout logging (`PIPELINEGUARD_JSON_LOGGING=true`), and optionally configure `PIPELINEGUARD_SLACK_WEBHOOK_URL` for `HIGH`/`CRITICAL` finding notifications.

## 7. Rollback

1. **Compose.** Restore the previous combined image tag or digest in `PIPELINEGUARD_RELEASE_IMAGE`, then run `pgcompose up -d --no-build --wait backend`. Keep the volume and Caddy configuration.
2. **Cloud Run.** Direct all traffic to the previous known-good revision with `gcloud run services update-traffic "$SERVICE" --region "$REGION" --to-revisions "${PREVIOUS_REVISION}=100"`. Verify the prior revision still has its pinned secrets and database access before redirecting traffic. [Cloud Run traffic rollback](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration)
3. **Database.** Keep the upgraded schema if the prior application supports it. If it does not, stop writes and restore the verified pre-upgrade backup or use point-in-time recovery. Review the migration downgrade and data impact before using `python -m app.migrate downgrade --yes --json`. Re-run health, login, and the smoke test after rollback.
