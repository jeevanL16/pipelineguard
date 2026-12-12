# PipelineGuard Feature Flags, Migrations & Operations Runbook

Every Phase B–G capability ships **OFF by default** (`false` / `dry_run: true`) behind explicit configuration flags. Leaving all optional flags unset preserves byte-for-byte pre-blueprint CLI, API, and database behavior.

---

## 1. Feature Flags & Environment Variables Reference

### 1.1 Backend API, Database & Hardening (`backend/app/config.py`)

| Variable | Default | Enables / Purpose | Notes |
|---|---|---|---|
| `PIPELINEGUARD_ENV` | `"development"` | Runtime mode (`development` or `production`) | Production requires HTTPS origins, PostgreSQL/explicit DB URL, Argon2id hash, and >=32-byte secrets |
| `DATABASE_URL` | `""` in prod; `"sqlite:///./pipelineguard.db"` in dev | SQLAlchemy DB engine (SQLite or PostgreSQL) | Required when `PIPELINEGUARD_ENV=production` |
| `PIPELINEGUARD_LOOPBACK_ACCESS` | `"false"` | Passwordless local loopback UI access in dev | Ignored in `production` |
| `PIPELINEGUARD_SERVE_DASHBOARD` | `"false"` | Serve built Vite `dashboard/dist` from FastAPI | Requires `PIPELINEGUARD_ALLOWED_ORIGINS` in prod |
| `PIPELINEGUARD_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` in dev; `""` in prod | `TrustedHostMiddleware` host allowlist | Wildcards (`*`) rejected |
| `PIPELINEGUARD_ALLOWED_ORIGINS` | Dev Vite/Uvicorn origins; `""` in prod | CORS exact origins | HTTPS-only in `production` |
| `PIPELINEGUARD_JWT_SECRET` | `""` | HS256 bearer JWT signing key (>=32 bytes) | Must differ from scanner token |
| `PIPELINEGUARD_DASHBOARD_USERNAME` | `""` | Operator login username (1–100 chars) | Required in prod |
| `PIPELINEGUARD_DASHBOARD_PASSWORD_HASH` | `""` | Argon2id password hash (`$argon2id$...`) | Generate via `app.auth.hash_password` |
| `PIPELINEGUARD_SCANNER_API_TOKEN` | `""` | CI scanner ingest bearer token (>=32 bytes) | Used for `POST /api/runs`, `POST /api/events` |
| `PIPELINEGUARD_JWT_EXPIRY_MINUTES` | `"30"` | Bearer JWT lifetime (`1`–`1440` min) | Validated on settings load |

### 1.2 Phase B–G Security & Observability Flags (All OFF by Default)

| Variable | Default | Subsystem | Policy YAML / Companion Config |
|---|---|---|---|
| `PIPELINEGUARD_ACCESS_ENABLED` | `"false"` | Phase C RBAC `AccessControlMiddleware` | `PIPELINEGUARD_ACCESS_POLICY` (copy [`access_policy.example.yml`](file:///d:/pipelineguard/security/access/access_policy.example.yml)) |
| `PIPELINEGUARD_ACCESS_POLICY` | `""` | Path to YAML RBAC / JIT / MFA policy | Fail-closed on invalid YAML / unmapped routes |
| `PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER` | `"false"` | `X-PipelineGuard-Role` loopback dev header | Only honored if flag `true` + non-prod + loopback IP |
| `PIPELINEGUARD_JIT_ENABLED` | Policy (`false`) | Phase C time-boxed JIT elevation (`security/access/jit.py`) | Configured in access policy `jit.enabled` |
| `PIPELINEGUARD_MFA_ENABLED` | Policy (`false`) | Phase C TOTP MFA (`security/access/mfa.py`) | Requires `PIPELINEGUARD_MFA_ENCRYPTION_KEY` (Fernet key) |
| `PIPELINEGUARD_RESPONSE_ENABLED` | `"false"` | Phase B Incident Response (`--response` hook) | `PIPELINEGUARD_RESPONSE_POLICY` / `PIPELINEGUARD_RESPONSE_CONFIG_PATH` ([`response_policy.example.yml`](file:///d:/pipelineguard/security/response/response_policy.example.yml)) |
| `PIPELINEGUARD_RESPONSE_DRY_RUN` | `"true"` | Non-destructive dry-run override | Set `"false"` ONLY with token env + evidence dir + allowlist |
| `PIPELINEGUARD_RESPONSE_GITHUB_API_URL` | `"https://api.github.com"` | Override GitHub REST / GHES base URL | Must be HTTPS unless `allow_insecure_http` explicit |
| `PIPELINEGUARD_RESPONSE_TOKEN_ENV` | `"GITHUB_TOKEN"` | Env var holding GitHub response token | Token never stored in YAML or logs |
| `PIPELINEGUARD_RESPONSE_EVIDENCE_DIR` | `""` | Evidence bundle directory (`dry_run=false` requires this!) | Fails closed if empty during live execution |
| `PIPELINEGUARD_ARTIFACT_INTEGRITY_ENABLED` | `"false"` | Phase D Ed25519/Cosign + SLSA verification hook | `--artifact-policy` ([`artifact_policy.example.yml`](file:///d:/pipelineguard/security/artifacts/integrity/artifact_policy.example.yml)) |
| `PIPELINEGUARD_ED25519_PUBLIC_KEY` | `""` | Inline PEM Ed25519 public key fallback | Alternative to `--public-key` / policy key path |
| `PIPELINEGUARD_INGEST_SCAN_ENABLED` | `"false"` | Phase E `LogEnvScanner` on `POST /api/events` `log_text` | Redacts secrets and stores length-capped redacted snippets |
| `PIPELINEGUARD_SECRET_FINGERPRINT_SALT` | Policy / ephemeral | HMAC-SHA256 salt for secret dedup fingerprints | Prevents plaintext secret leakage in dedup hashes |
| `PIPELINEGUARD_CI_ADAPTERS_ENABLED` | `"false"` | Phase F multi-CI static adapters (`--ci-adapters`) | `PIPELINEGUARD_CI_POLICY` ([`ci_policy.example.yml`](file:///d:/pipelineguard/security/ci/ci_policy.example.yml)) |
| `PIPELINEGUARD_WEBHOOK_SECRET` | `""` | Phase F HMAC-SHA256 webhook verification secret | Referenced by `ci_policy.yml` `telemetry.webhook_secret_env` |
| `PIPELINEGUARD_GITHUB_PROXY_ENABLED` | `"false"` | Phase G2 backend SSRF-hardened GitHub proxy (`/api/github/repo-meta`) | Pair with Vite build flag `VITE_USE_BACKEND_GITHUB_PROXY=true` |
| `PIPELINEGUARD_GITHUB_API_BASE_URL` | `"https://api.github.com"` | Proxy upstream GitHub / GHES base URL | Host must appear in `PIPELINEGUARD_GITHUB_ALLOWED_HOSTS` |
| `PIPELINEGUARD_GITHUB_ALLOWED_HOSTS` | `"api.github.com"` | Strict upstream host allowlist for proxy | Prevents SSRF and cross-host redirects |
| `PIPELINEGUARD_GITHUB_PROXY_TOKEN_ENV` | `"GITHUB_TOKEN"` | Server-side env var name for optional GitHub PAT | Sent server-side only; never exposed to browser |
| `PIPELINEGUARD_GITHUB_PROXY_TIMEOUT` | `"10.0"` | Upstream HTTP timeout in seconds | Must be `> 0` |
| `PIPELINEGUARD_GITHUB_PROXY_MAX_BYTES` | `"262144"` | Max upstream JSON payload (`256 KiB`) | Must be `>= 1024` |
| `PIPELINEGUARD_GITHUB_PROXY_RATE_LIMIT` | `"30"` | Max proxy requests per minute per operator | Must be `>= 1` |
| `PIPELINEGUARD_METRICS_ENABLED` | `"false"` | Phase G3 Prometheus `/metrics` endpoint | Protected by `PIPELINEGUARD_METRICS_TOKEN` (`Bearer` or `X-Metrics-Token`) |
| `PIPELINEGUARD_METRICS_TOKEN` | `""` | Bearer / `X-Metrics-Token` secret for `/metrics` | Fails closed (`503` / `401`) if metrics enabled without token |
| `PIPELINEGUARD_JSON_LOGGING` | `"false"` | Phase G3 structured JSON logs with Phase E redaction | Wraps root & `pipelineguard.*` handlers |
| `PIPELINEGUARD_SLACK_WEBHOOK_URL` | `""` | Optional Slack Incoming Webhook URL | Allowed hosts: `hooks.slack.com`, `hooks.slack-gov.com` (HTTPS) |
| `PIPELINEGUARD_ALERT_ENABLED` | `"true"` | Global Slack dispatch toggle when webhook is set | Disabled automatically if webhook URL is blank |
| `PIPELINEGUARD_ALERT_MIN_SEVERITY` | `"HIGH"` | Minimum severity (`INFO`/`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`) | Controls Slack alert threshold |
| `PIPELINEGUARD_ALERT_ON_NEW_EVENT` | `"true"` | Dispatch Slack alert on `SecurityEvent` insert commit | Non-blocking post-commit hook |
| `PIPELINEGUARD_ALERT_ON_STATUS_CHANGE` | `"false"` | Dispatch Slack alert on event status change | Off by default to limit alert noise |
| `VITE_USE_BACKEND_GITHUB_PROXY` | Unset (`false`) | Frontend build flag routing repo lookup via backend | Used during `npm run build` in `dashboard/` |

### 1.3 Repository Scanning & Demo Data Isolation Flags (`R1`–`R5`, `backend/app/config.py`)

| Variable | Default | Enables / Purpose | Notes |
|---|---|---|---|
| `PIPELINEGUARD_DEMO_MODE` | `"false"` | Include seeded `is_demo=true` rows in API lists & allow `seed.py` | When `false`, seeded demo rows remain excluded from console & counts |
| `PIPELINEGUARD_SCAN_ON_CONNECT` | `"true"` | Trigger bounded background CI scan on `POST /api/pipelines` | Also triggerable on demand via `POST /api/pipelines/{id}/scan` |
| `PIPELINEGUARD_SCAN_MAX_FILES` | `"25"` | Maximum CI workflow/config files fetched per scan (`>= 1`) | Enforced by `backend/app/services/repo_scanner.py` |
| `PIPELINEGUARD_SCAN_MAX_FILE_BYTES` | `"262144"` | Maximum decoded byte size per CI file (`256 KiB`) | Must be `>= 1024`; decoded & scanned strictly in memory (`yaml.safe_load`) |
| `PIPELINEGUARD_SCAN_MAX_TOTAL_BYTES` | `"1048576"` | Maximum total byte budget across all CI files per scan (`1 MiB`) | Fails scan cleanly if exceeded |
| `PIPELINEGUARD_SCAN_RATE_LIMIT` | `"20"` | Rate limit (`requests / minute`) on manual scan triggers (`>= 1`) | Shared per-operator sliding window on `POST /api/pipelines/{id}/scan` |
| `PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS` | `"0.35"` | Sequential delay (`seconds`) between repos in `"Scan all pipelines"` (`>= 0`) | Honors GitHub limits and stops batch cleanly on HTTP `429` |
| `PIPELINEGUARD_COOKIE_SECURE` | `"true"` in prod; `"false"` in dev | Forces `Secure` flag on operator session cookies | Production startup refuses `"false"` |

> **Single-Operator Scope Note (`R5`):** PipelineGuard authenticates a single operator account (`DashboardUser`) plus CI scanner bearer tokens; per-user ownership / multi-tenant isolation columns are intentionally omitted at this stage. All API list queries filter cleanly by `pipeline_id` and `is_demo`.

---

## 2. Database Migrations Runbook (`python -m backend.app.migrate`)

Backend uses an idempotent SQLAlchemy migration CLI supporting both **SQLite** and **PostgreSQL** (`--database-url` defaults to `DATABASE_URL` or local `sqlite:///./pipelineguard.db`). Startup (`create_app()` lifespan) also calls `ensure_g1_schema_preflight(engine)` so pre-G1 SQLite/PostgreSQL databases automatically receive G1 nullable columns or fail closed with a clear `RuntimeError`.

### Additive Schema Additions

- **G1 Nullable Columns ([`backend/app/migrations/g1_additive_columns.py`](file:///d:/pipelineguard/backend/app/migrations/g1_additive_columns.py)):**
  - `security_events`: `file_path VARCHAR(500)`, `line_number INTEGER`, `code_snippet VARCHAR(512)`
  - `pipeline_runs`: `risk_score INTEGER`
- **R2 Real Scans & Demo Isolation Columns ([`backend/app/migrations/r2_real_scans_and_demo.py`](file:///d:/pipelineguard/backend/app/migrations/r2_real_scans_and_demo.py)):**
  - `pipelines`: `is_demo BOOLEAN`, `last_scan_at DATETIME`, `last_scan_status VARCHAR(24)`, `last_scan_ref VARCHAR(120)`, `last_scan_error VARCHAR(500)`, `last_scan_files INTEGER`
  - `pipeline_runs`: `is_demo BOOLEAN`
  - `security_events`: `is_demo BOOLEAN`, `fingerprint VARCHAR(128)` (indexed via `ix_security_events_fingerprint`), `commit_sha VARCHAR(64)`
  - `audit_logs`: `is_demo BOOLEAN`, `reason VARCHAR(500)`
- **Phase B/C/E Additive Tables:**
  - `response_action_logs` (`security/response/migrations/m001_response_action_logs.py`)
  - `jit_role_grants`, `mfa_enrollments`, `mfa_used_tokens`, `access_audit_logs` (`security/access/migrations/m001..m003`)
  - `secret_rotation_logs` (`security/secrets/protection/migrations/m001_secret_rotation_logs.py`)

### Commands

```bash
# Preview planned SQL/steps without mutating the database
python -m backend.app.migrate upgrade --dry-run --json

# Apply all additive G1 + R2 columns and Phase B/C/E tables idempotently
python -m backend.app.migrate upgrade --json

# Inspect or remove rows tagged is_demo=true (never modifies real repository scan rows)
python -m backend.app.migrate purge-demo --dry-run
python -m backend.app.migrate purge-demo --yes

# Override database URL explicitly (e.g., PostgreSQL)
python -m backend.app.migrate upgrade --database-url "postgresql+psycopg2://user:pass@127.0.0.1:5432/pipelineguard"

# Roll back additive columns and tables cleanly (requires --yes; prints table row counts)
python -m backend.app.migrate downgrade --yes --json
```

---

## 3. Safe Feature Enablement Procedures

1. **Incident Response & Forensics (Phase B):**
   - Copy [`security/response/response_policy.example.yml`](file:///d:/pipelineguard/security/response/response_policy.example.yml) to an untracked location outside git tracking (e.g., `/etc/pipelineguard/response_policy.yml`).
   - Start in dry-run (`dry_run: true`): `python -m security.workflow scan .github/workflows --response --response-policy /path/to/response_policy.yml`.
   - Before setting `dry_run: false`, set `PIPELINEGUARD_RESPONSE_EVIDENCE_DIR` to a persistent writable directory, keep `allowed_repositories` narrowly scoped, and export the GitHub token env var named by `token_env_var`.
2. **RBAC, JIT & MFA (Phase C):**
   - Run `python -m backend.app.migrate upgrade`.
   - Copy [`security/access/access_policy.example.yml`](file:///d:/pipelineguard/security/access/access_policy.example.yml), verify every route matches `route_operations` (unmapped routes fail closed when `fail_closed_unmapped: true`), and set `PIPELINEGUARD_ACCESS_ENABLED=true` + `PIPELINEGUARD_ACCESS_POLICY=/path/to/access_policy.yml`.
   - Keep `PIPELINEGUARD_ALLOW_DEV_ROLE_HEADER=false` everywhere outside isolated loopback development.
   - To enable MFA enforcement, generate a Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), store it in `PIPELINEGUARD_MFA_ENCRYPTION_KEY`, and set `mfa.enabled: true`.
3. **Artifact Signing & Provenance Verification (Phase D):**
   - Generate or supply an Ed25519 keypair (`chmod 0600` on POSIX private keys) or configure Sigstore Cosign OIDC `expected_identity` + `oidc_issuer` in a copy of [`artifact_policy.example.yml`](file:///d:/pipelineguard/security/artifacts/integrity/artifact_policy.example.yml).
   - Run: `python -m security.artifacts.artifact_cli verify dist/app.tar.gz --hashes-file dist/SHA256SUMS --verify-signature dist/app.tar.gz.sig --signer-backend ed25519 --public-key pub.pem --provenance dist/app.intoto.jsonl --artifact-policy /path/to/artifact_policy.yml --json`.
4. **API Log Ingestion Scan (Phase E) & Multi-CI Adapters (Phase F):**
   - Enable API scan on `POST /api/events` with `PIPELINEGUARD_INGEST_SCAN_ENABLED=true` (all snippets and finding descriptions pass through `LogEnvScanner` + `redact_secret_text` prior to DB write).
   - Enable multi-CI static normalization on CLI with `python -m security.workflow scan .gitlab-ci.yml --ci-adapters --ci-policy /path/to/ci_policy.yml`.
5. **Observability & Containerized Deployment (Phase G):**
   - Set `PIPELINEGUARD_METRICS_ENABLED=true`, provide a high-entropy `PIPELINEGUARD_METRICS_TOKEN`, and optionally set `PIPELINEGUARD_JSON_LOGGING=true`.
   - For Compose/K8s, copy [`deploy/docker/.env.example`](file:///d:/pipelineguard/deploy/docker/.env.example) to `.env` (gitignored), populate all required passwords/hashes/tokens (compose fails fast if unset), and launch `docker compose -f deploy/docker/docker-compose.yml up -d`.

---

## 4. Live Verification Checklist (Upgrading `Mock-verified` / `CI-verified` / `Library-only` Items)

Run the checks below against real external infrastructure and credentials to promote items in [`docs/blueprint_status.md`](./blueprint_status.md) from `Mock-verified` / `Library-only` / `CI-verified` to `Implemented`:

- [ ] **Gitleaks Local Host Verification:** Install `gitleaks v8.30.1` on Windows per [`docs/gitleaks_and_linux_verification.md`](./gitleaks_and_linux_verification.md) and confirm `python -m pytest -rs security/secrets/tests --no-cov` reports **35 passed, 0 skipped**. *(Already `CI-verified` on Ubuntu in CI run `48728024612`.)*
- [x] **Sigstore Cosign Live Keyed Verification:** `cosign v2.4.1` live keyed `generate-key-pair` + `CosignSigner.sign()` + `verify()` + tamper test passed in CI job `149802903293` (`test_optional_live_cosign_keyed_sign_verify_and_tamper`). *(Keyless OIDC mode still requires a live workload identity token.)*
- [ ] **Artifact Registries (`Artifactory`, `Nexus`, `CodeArtifact`):** Expose CLI subcommands or run `ArtifactoryAdapter` / `NexusAdapter` / `CodeArtifactAdapter` against staging repositories with real bearer tokens to test upload, SHA-256 roundtrip fetch, and `409` immutability enforcement.
- [x] **HashiCorp Vault Live Dev Container Integration:** `hashicorp/vault:1.18.3` service container passed `test_optional_vault_dev_container_integration` (`rotate -> read_metadata v1/v2 -> revoke`) in CI job `149802902259`. *(Staging/production cluster TLS + AWS/Azure cloud KMS checks remain pending.)*
- [ ] **AWS Secrets Manager & Azure Key Vault:** Install optional `boto3` / `azure-identity` + `azure-keyvault-secrets`, test metadata read + rotation against non-production cloud secrets, and wire HTTP/CLI approval flows if interactive rotation is required.
- [ ] **Live Incident Response Actions:** Execute `GitHubActionsProvider` (`cancel_run`, `disable_workflow`) and `RollbackAction` with `dry_run: false` against a dedicated disposable sandbox GitHub repository and verify forensic `.zip` SHA-256 manifest + GitHub API `202`/`204` responses.
- [ ] **Live Multi-CI & Telemetry Integrations:** Run PipelineGuard inside live GitLab CI, Jenkins, CircleCI, and Tekton pipelines; expose FastAPI webhook/SBOM routes if live event ingestion and OSV dependency scanning from HTTP/CLI are desired.
- [ ] **Access Control HTTP Endpoints:** Add authenticated `/api/access/*` admin/MFA-enrollment HTTP routes backed by `JitElevationService` and `MfaService` (`security/access/{jit,mfa}.py`) if self-service or operator HTTP workflows are required.
- [ ] **Kubernetes Cluster Apply Smoke Test:** Apply `deploy/k8s/*.yaml` (paired with real `Secret` manifests in a secret manager / sealed secret) into a `kind` or staging cluster, verify non-root UID `10001`/`101`, `readOnlyRootFilesystem`, and `NetworkPolicy` isolation end-to-end.
