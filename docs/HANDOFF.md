# PipelineGuard v1.1.0 — Operator Deployment Handoff

- **Repository:** `https://github.com/jeevanL16/pipelineguard.git`
- **Release Tag:** `v1.1.0` (`0bf04e564c85d64049b667e5ed3e9b3a384e7461`)
- **Release Assets (SBOMs + Checksums):** `https://github.com/jeevanL16/pipelineguard/releases/tag/v1.1.0`
- **Detailed Reference:** [`docs/DEPLOY.md`](./DEPLOY.md) | **Security Contact:** [`SECURITY.md`](../SECURITY.md)

> Licensing is currently held pending co-author agreement; deploy internally from the approved `v1.1.0` tag only and keep all credentials outside git.

---

## 1. Quick Start — Option A: Docker Compose + Caddy TLS Proxy (8 Commands)

Run on a Linux host with Docker Compose, Caddy, TCP `80`/`443` open, and DNS pointing `$PIPELINEGUARD_HOSTNAME` to the host:

```bash
# 1. Clone pinned release tag
git clone --branch v1.1.0 --depth 1 https://github.com/jeevanL16/pipelineguard.git && cd pipelineguard

# 2. Build combined API + Dashboard image (same-origin CSP & session cookie)
export PIPELINEGUARD_RELEASE_IMAGE="pipelineguard:v1.1.0" PIPELINEGUARD_HOSTNAME="guard.example.com"
docker build --target with-dashboard -f deploy/docker/Dockerfile.backend -t "$PIPELINEGUARD_RELEASE_IMAGE" .

# 3. Copy env template and populate generated secrets (single-quote Argon2id $argon2id$... values)
cp deploy/docker/.env.example deploy/docker/.env && chmod 600 deploy/docker/.env  # then edit secrets

# 4. Start PostgreSQL and wait until healthy
docker compose --env-file deploy/docker/.env -f deploy/docker/docker-compose.yml -f deploy/docker/compose.edge.yml up -d --wait postgres

# 5. Apply idempotent schema preflight and upgrade migration
docker compose --env-file deploy/docker/.env -f deploy/docker/docker-compose.yml -f deploy/docker/compose.edge.yml run --rm --no-deps backend \
  python -c 'from app.database import engine; from app.integrations import ensure_g1_schema_preflight; from app.migrate import main; ensure_g1_schema_preflight(engine); raise SystemExit(main(["upgrade", "--json"]))'

# 6. Validate production invariants and DB schema (must return ok: true)
docker compose --env-file deploy/docker/.env -f deploy/docker/docker-compose.yml -f deploy/docker/compose.edge.yml run --rm --no-deps backend \
  python scripts/preflight.py --check-db --json

# 7. Start the backend container (bound to 127.0.0.1:8000) and verify local health
docker compose --env-file deploy/docker/.env -f deploy/docker/docker-compose.yml -f deploy/docker/compose.edge.yml up -d --no-build --wait backend && curl -fsS http://127.0.0.1:8000/api/health

# 8. Configure /etc/caddy/Caddyfile (`guard.example.com { reverse_proxy 127.0.0.1:8000 }`), reload Caddy, and verify HTTPS
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && sudo systemctl reload caddy && curl -fsS "https://${PIPELINEGUARD_HOSTNAME}/api/health"
```

---

## 2. Quick Start — Option B: Google Cloud Run + Cloud SQL (8 Commands)

Requires provisioned Artifact Registry (`REPO_URI`), Cloud SQL PostgreSQL 16 instance (`PROJECT:REGION:INSTANCE`, PITR/backups enabled), service account (`SERVICE_ACCOUNT` with `roles/cloudsql.client` + Secret Manager access), and Secret Manager secrets (`pg-migration-db`, `pg-service-db`, `pg-password-hash`, `pg-jwt`, `pg-scanner`, optional `pg-github`):

```bash
# 1. Clone pinned release tag and set target metadata
git clone --branch v1.1.0 --depth 1 https://github.com/jeevanL16/pipelineguard.git && cd pipelineguard
export REGION="us-central1" SERVICE="pipelineguard" CLOUD_SQL_INSTANCE="PROJECT:REGION:INSTANCE" RELEASE_IMAGE="REGION-docker.pkg.dev/PROJECT/REPO/pipelineguard:v1.1.0"

# 2. Build combined image and push to Artifact Registry (record resulting @sha256: digest URL)
docker build --target with-dashboard -f deploy/docker/Dockerfile.backend -t "$RELEASE_IMAGE" . && docker push "$RELEASE_IMAGE"

# 3. Store the Cloud SQL connection URLs & secrets in Secret Manager (`pg-migration-db`, `pg-service-db`, `pg-password-hash`, `pg-jwt`, `pg-scanner`, optional `pg-github`)
printf '%s' "postgresql+psycopg2://USER:ENCODED_PASS@/pipelineguard?host=/cloudsql/${CLOUD_SQL_INSTANCE}" | gcloud secrets create pg-service-db --data-file=-

# 4. Deploy one-shot migration Cloud Run Job using the exact same image
gcloud run jobs deploy "${SERVICE}-migrate" --region "$REGION" --image "$RELEASE_IMAGE" --service-account "$SERVICE_ACCOUNT" --set-cloudsql-instances "$CLOUD_SQL_INSTANCE" --set-env-vars "PIPELINEGUARD_ENV=development" --set-secrets "DATABASE_URL=pg-migration-db:latest" --tasks 1 --max-retries 0 --command python --args='^|^-c|from app.database import engine; from app.integrations import ensure_g1_schema_preflight; from app.migrate import main; ensure_g1_schema_preflight(engine); raise SystemExit(main(["upgrade", "--json"]))'

# 5. Execute the schema migration job and wait for completion before serving traffic
gcloud run jobs execute "${SERVICE}-migrate" --region "$REGION" --wait

# 6. Resolve HTTPS host (`HOST`) and deploy single-instance gen2 Cloud Run service (in-memory scan queue requires min=max=1 and --no-cpu-throttling)
export HOST="${SERVICE}-HASH-uc.a.run.app"  # or your mapped HTTPS custom domain (no scheme)
gcloud run deploy "$SERVICE" --region "$REGION" --image "$RELEASE_IMAGE" --service-account "$SERVICE_ACCOUNT" --port 8000 --execution-environment gen2 --allow-unauthenticated --no-cpu-throttling --min-instances=1 --max-instances=1 --set-cloudsql-instances "$CLOUD_SQL_INSTANCE" --set-env-vars "PIPELINEGUARD_ENV=production,PIPELINEGUARD_SERVE_DASHBOARD=true,PIPELINEGUARD_ALLOWED_HOSTS=$HOST,PIPELINEGUARD_ALLOWED_ORIGINS=https://$HOST,PIPELINEGUARD_DASHBOARD_USERNAME=operator" --set-secrets "DATABASE_URL=pg-service-db:latest,PIPELINEGUARD_DASHBOARD_PASSWORD_HASH=pg-password-hash:latest,PIPELINEGUARD_JWT_SECRET=pg-jwt:latest,PIPELINEGUARD_SCANNER_API_TOKEN=pg-scanner:latest,GITHUB_TOKEN=pg-github:latest"

# 7. Confirm live HTTPS service health
SERVICE_URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)') && curl -fsS "${SERVICE_URL}/api/health"

# 8. Run authenticated acceptance smoke checks (with PG_SMOKE_PASSWORD & PG_SMOKE_SCANNER_TOKEN exported)
python scripts/smoke_test.py --base-url "$SERVICE_URL"
```

---

## 3. Environment Variable Reference & Secret Generation

| Variable | Production Requirement (`config.py`) | Generation / Example |
|---|---|---|
| `PIPELINEGUARD_ENV` | `"production"` (fails closed otherwise) | `production` |
| `DATABASE_URL` | PostgreSQL URL (`postgresql+psycopg2://...`); SQLite refused | Managed DB / Compose `postgres` service |
| `PIPELINEGUARD_ALLOWED_HOSTS` | Explicit comma-separated hosts (no `*`) | `guard.example.com,backend` |
| `PIPELINEGUARD_ALLOWED_ORIGINS` | Explicit `https://` origins (no path/userinfo/`*`) | `https://guard.example.com` |
| `PIPELINEGUARD_DASHBOARD_USERNAME` | Operator login (`1..100` chars) | `operator` |
| `PIPELINEGUARD_DASHBOARD_PASSWORD_HASH` | `$argon2id$...` hash (password `15..1024` chars) | `python -c "import getpass, sys; sys.path.insert(0,'backend'); from app.auth import hash_password; print(hash_password(getpass.getpass()))"` |
| `PIPELINEGUARD_JWT_SECRET` | Random `>= 32` bytes, distinct from scanner token | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `PIPELINEGUARD_SCANNER_API_TOKEN` | Random `>= 32` bytes, distinct from JWT secret | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `PIPELINEGUARD_COOKIE_SECURE` | `"true"` (default in production) | `true` |
| `PIPELINEGUARD_LOOPBACK_ACCESS` | `"false"` (refused if `true` in production) | `false` |
| `PIPELINEGUARD_DEMO_MODE` | `"false"` (refused if `true` in production) | `false` |
| `GITHUB_TOKEN` | Recommended fine-grained PAT (`Contents: Read`, `Metadata: Read`) | Raises GitHub API limit `60` -> `5,000 req/hr` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Compose DB bootstrap credentials (required by `docker-compose.yml`) | `pipelineguard` / `pipelineguard` / `secrets.token_urlsafe(24)` |
| `GF_SECURITY_ADMIN_PASSWORD` | Required by `docker-compose.yml` YAML validation | `python -c "import secrets; print(secrets.token_urlsafe(20))"` |

Optional security/feature flags (`PIPELINEGUARD_ACCESS_ENABLED`, `PIPELINEGUARD_RESPONSE_ENABLED`, `PIPELINEGUARD_INGEST_SCAN_ENABLED`, `PIPELINEGUARD_GITHUB_PROXY_ENABLED`, `PIPELINEGUARD_METRICS_ENABLED`, `PIPELINEGUARD_JSON_LOGGING`) default to `"false"` and should stay unset unless explicitly required.

---

## 4. Verification Commands & Expected Output

1. **Preflight:**
   ```bash
   python scripts/preflight.py --env-file deploy/docker/.env --check-db --json
   ```
   Expected result (`exit 0`): JSON with `"ok": true`, all checks `"PASS"` (or optional `"WARN"` only on `github_token` if `GITHUB_TOKEN` is intentionally omitted), and zero `"FAIL"` entries.

2. **End-to-End Smoke Test (No external GitHub calls):**
   ```bash
   PG_SMOKE_PASSWORD="<prompted>" PG_SMOKE_SCANNER_TOKEN="<from-secret-store>" python scripts/smoke_test.py --base-url https://guard.example.com
   ```
   Expected stdout (`exit 0`):
   ```text
   SMOKE_TEST_OK: url=https://guard.example.com version=1.1.0 sha=0bf04e564c85d64049b667e5ed3e9b3a384e7461 pipeline=pipe-smoke-<8-hex>
   ```
   *(Optional real GitHub scan check: `python scripts/smoke_deploy.py https://guard.example.com actions/checkout actions/setup-node`.)*

---

## 5. Backup & Rollback

- **PostgreSQL Backup & Restore Verification:**
  ```bash
  pg_dump -Fc --no-owner --no-acl "$DATABASE_URL" > "pipelineguard_$(date -u +%Y%m%dT%H%M%SZ).dump"
  pg_restore --clean --if-exists --no-owner --no-acl -d "$SCRATCH_DATABASE_URL" pipelineguard_*.dump
  ```
- **Rollback (Compose):** Set `PIPELINEGUARD_RELEASE_IMAGE` back to the prior image tag/digest and run `docker compose ... up -d --no-build --wait backend`.
- **Rollback (Cloud Run):** `gcloud run services update-traffic "$SERVICE" --region "$REGION" --to-revisions "${PREVIOUS_REVISION}=100"`.
- **Database Rollback:** Prefer forward-compatible additive schema retention or PITR / `pg_restore` from pre-upgrade dump; inspect impact before running `python -m app.migrate downgrade --yes --json`.

---

## 6. What to Send Back After Deployment

Reply with the following outputs **with all secrets, tokens, hashes, and `DATABASE_URL` credentials redacted**:
1. Output of `curl -fsS https://<your-domain>/api/health`
2. Full JSON output of `python scripts/preflight.py --check-db --json` (contains pass/fail states only, never secret values)
3. Exact `SMOKE_TEST_OK: ...` line from `python scripts/smoke_test.py --base-url https://<your-domain>` (and `smoke_deploy.py` summary if run)
4. Confirmation of whether `GITHUB_TOKEN` (read-only fine-grained PAT) was bound (`PASS` vs `WARN` in preflight) and the running commit SHA / image tag.
