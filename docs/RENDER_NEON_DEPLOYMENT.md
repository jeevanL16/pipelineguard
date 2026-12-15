# PipelineGuard v1.1.0 — Render + Neon Deployment

This runbook deploys the combined FastAPI and React dashboard Docker image from `Dockerfile.render` to Render with a Neon PostgreSQL database.

Do not commit secrets or database credentials. Store all production values as Render environment variables.

## 1. Deployment architecture

```text
Browser -> Render HTTPS -> FastAPI/Uvicorn :$PORT
                         -> /api/* and /app/*
                         -> Neon PostgreSQL over TLS
```

The container serves the React landing page and `/app/*` dashboard from the same origin as FastAPI.

## 2. Neon setup

1. Create or select a Neon PostgreSQL project and database.
2. Copy the Neon connection string.
3. Keep `sslmode=require` or Neon's equivalent TLS query parameter.
4. Keep the Neon connection string as a secret. Do not add it to Git or `Dockerfile.render`.

The application accepts these SQLAlchemy-compatible schemes:

- `postgresql+psycopg2://...`
- `postgresql://...` (normalized automatically)
- `postgres://...` (normalized automatically)

The preferred Render value is:

```text
postgresql+psycopg2://USER:PASSWORD@HOST/DATABASE?sslmode=require
```

PipelineGuard also safely normalizes provider URLs. If Neon or a hosting provider supplies `postgresql+psycopg://...` or `postgresql://...`, the application rewrites it to `postgresql+psycopg2://...` before SQLAlchemy creates the engine. This prevents SQLAlchemy from trying to use psycopg 3, which is not installed. The existing `psycopg2-binary==2.9.13` dependency is retained. Neon SSL query parameters are preserved.

## 3. Render Web Service settings

Create a **Web Service** from the `saikiran-render-deploy` deployment branch or from an approved tag/commit containing `Dockerfile.render`.

- Runtime: Docker
- Dockerfile path: `Dockerfile.render`
- Docker build context: `.`
- Docker build target: `with-dashboard`
- Health check path: `/api/health`
- Start command: leave blank
- Region: any region with acceptable Neon latency

The Dockerfile starts Uvicorn on `0.0.0.0` and uses Render's `PORT` variable.

## 4. Render environment variables

Set these in Render's Environment settings:

| Variable | Required value |
|---|---|
| `PIPELINEGUARD_ENV` | `production` |
| `DATABASE_URL` | Neon PostgreSQL URL; TLS enabled |
| `PIPELINEGUARD_ALLOWED_HOSTS` | Render hostname only, comma-separated if needed; no `*` |
| `PIPELINEGUARD_ALLOWED_ORIGINS` | Exact `https://` Render origin; no paths or wildcard |
| `PIPELINEGUARD_DASHBOARD_USERNAME` | Operator username |
| `PIPELINEGUARD_DASHBOARD_PASSWORD_HASH` | Generated Argon2id operator password hash |
| `PIPELINEGUARD_JWT_SECRET` | Cryptographically random secret, at least 32 bytes |
| `PIPELINEGUARD_SCANNER_API_TOKEN` | Distinct random secret, at least 32 bytes |
| `PIPELINEGUARD_COOKIE_SECURE` | `true` |
| `PIPELINEGUARD_LOOPBACK_ACCESS` | `false` |
| `PIPELINEGUARD_DEMO_MODE` | `false` |
| `PIPELINEGUARD_SERVE_DASHBOARD` | `true` |

After the Render hostname is assigned, use its hostname and origin. Do not use a placeholder hostname as a final production setting.

Optional:

| Variable | Purpose |
|---|---|
| `GITHUB_TOKEN` | Fine-grained read-only GitHub token for higher repository API limits |
| `PIPELINEGUARD_JSON_LOGGING` | Set `true` for redacted JSON logs |
| `PIPELINEGUARD_METRICS_ENABLED` | Keep `false` unless `/metrics` is required |

## 5. Secret generation on Kali Linux

Run secret-generation commands only on the operator's Kali machine. Never paste secret output into Git or screenshots.

Generate distinct random values:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(32))'
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Assign the two unrelated outputs to `PIPELINEGUARD_JWT_SECRET` and `PIPELINEGUARD_SCANNER_API_TOKEN`.

Generate the operator password hash with `getpass` so the password is not placed in shell history:

```bash
cd /home/saikiran/pipelineguard
backend/.venv/bin/python -c "import getpass, sys; sys.path.insert(0, 'backend'); from app.auth import hash_password; print(hash_password(getpass.getpass('Operator password: ')))"
```

Store the resulting `$argon2id$...` value only in Render's secret environment settings.

## 6. Safe migration procedure

Never run downgrade or purge-demo during normal deployment.

Before the first deployment, take/export a database backup or snapshot from Neon if the database already contains data.

Run preflight locally only after setting environment variables in a process environment or an external secret-injection system:

```bash
cd /home/saikiran/pipelineguard
export PIPELINEGUARD_ENV=production
# Export DATABASE_URL and all other required production variables from your secret manager.
backend/.venv/bin/python scripts/preflight.py --check-db --json
```

Do not write real secrets into `.env` files or shell scripts committed to Git.

Preview migrations without writing destructive changes:

```bash
PYTHONPATH=backend backend/.venv/bin/python -m app.migrate upgrade --database-url "$DATABASE_URL" --dry-run --json
```

Apply only additive migrations:

```bash
PYTHONPATH=backend backend/.venv/bin/python -m app.migrate upgrade --database-url "$DATABASE_URL" --json
```

Then run the database preflight again:

```bash
backend/.venv/bin/python scripts/preflight.py --check-db --json
```

The migration command returns success only for the upgrade path. Do not run `downgrade` or `purge-demo` unless performing a separately approved maintenance operation.

## 7. Render pre-deploy command

Do not assume that a pre-deploy command is available on the Render Free plan. Render configuration that offers a pre-deploy step may require a supported paid service type.

For this deployment, use the safer manual migration procedure from Kali instead:

1. Preview migrations with `--dry-run`.
2. Review the output for no `downgrade` or `purge-demo` direction.
3. Apply only `upgrade` after explicit approval.
4. Deploy the service only after migration preflight succeeds.

If the Render service UI provides a pre-deploy command and the plan supports it, the command can be the additive upgrade command. However, the default and safest free-tier procedure is the Kali preview and upgrade workflow above.

If Neon connection startup fails, verify the URL includes TLS, the branch/role access is enabled for the Render network, and credentials are percent-encoded.

## 8. Docker validation in Kali Linux

Build the approved image:

```bash
cd /home/saikiran/pipelineguard
docker build --target with-dashboard -f Dockerfile.render -t pipelineguard:v1.1.0-render .
```

Run locally with only disposable development settings:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -e PORT=8000 \
  -e PIPELINEGUARD_ENV=development \
  -e PIPELINEGUARD_LOOPBACK_ACCESS=true \
  -e PIPELINEGUARD_SERVE_DASHBOARD=true \
  -e DATABASE_URL=sqlite:////tmp/pipelineguard.db \
  pipelineguard:v1.1.0-render
```

SQLite in this command is limited to disposable local container validation and must never be used on Render.

Check endpoints:

```bash
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/
```

## 9. Backend test and build commands

Frontend:

```bash
cd /home/saikiran/pipelineguard
npm --prefix dashboard run build
npm --prefix dashboard test
npm --prefix dashboard run lint
```

Backend deployment tests:

```bash
cd /home/saikiran/pipelineguard
PYTHONPATH=backend:. backend/.venv/bin/python -m pytest -q -o addopts='' \
  backend/tests/test_production_config.py \
  backend/tests/test_preflight_script.py \
  backend/tests/test_g4_postgres_and_flag_equivalence.py
```

Live Neon PostgreSQL tests require a separately created and explicitly approved test URL:

```bash
export PIPELINEGUARD_TEST_POSTGRES_URL='<Neon-test-database-URL-with-TLS>'
PYTHONPATH=backend:. backend/.venv/bin/python -m pytest -q -o addopts='' \
  backend/tests/test_g4_postgres_and_flag_equivalence.py
```

This test module performs database table changes and downgrades. It is safe only against a disposable Neon test database, never a production database.

## 10. Post-deployment verification

1. Verify `https://<render-host>/api/health` reports `1.1.0` and is healthy.
2. Verify `/` serves the public React landing page.
3. Verify `/app` requires and permits operator authentication.
4. Verify unauthenticated `/api/pipelines` returns `401`.
5. Run the authenticated smoke test from a trusted Kali machine:

```bash
PG_SMOKE_PASSWORD='<provided-at-runtime>' \
PG_SMOKE_SCANNER_TOKEN='<provided-at-runtime>' \
backend/.venv/bin/python scripts/smoke_test.py --base-url https://<render-host>
```

Do not pass real credentials on a shell command line. Prefer a secret-injected environment in an approved terminal session.

## 11. Free-tier and availability blockers

- Render free Web Services may sleep and have cold-start delays.
- Render does not guarantee persistent compute storage; PostgreSQL data belongs in Neon.
- Neon free-tier limits or suspended branches can prevent database connections.
- A background scan queue is in-memory. Keep one Render instance and allow in-process work to finish.
- External GitHub repository scans require outbound network access and optionally `GITHUB_TOKEN`.
- Deployment is not complete until Neon connectivity, migrations, TLS, login, dashboard, and smoke tests succeed.
