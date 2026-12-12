# PipelineGuard v1.0.0 — Live Demo Walkthrough & Review Q&A Guide

## 1. Pre-Demo Host Checklist (15 Minutes Before Review)

1. Verify workspace & branch cleanliness:
   ```bash
   git status --short
   python scripts/check_zero_byte_files.py
   ```
2. Verify backend & frontend build:
   ```bash
   cd dashboard && npm run build && cd ..
   ```
3. Confirm demo database state (two clean alternatives):
   - **Live connected repo mode (`PIPELINEGUARD_DEMO_MODE=false`, recommended):** start server with a fresh or real scanned SQLite DB and verify at least two public GitHub repositories are already scanned (so findings display real `.github/workflows/*.yml`, line numbers, and commit SHAs even before touching the network during Q&A).
   - **Offline fallback:** configure `PIPELINEGUARD_DEMO_MODE=true` ONLY in isolated local dev (`seed.py`) if network access fails at the venue (rows appear visibly badged **`Demo`**), OR keep the two previously scanned real repos cached in SQLite (no external internet required to inspect existing findings, Drawer, Artifacts SHA-256 verifier, or Audit Log).
4. Recommended GitHub token setup: export a fine-grained read-only PAT (`Contents: Read-only`, `Metadata: Read-only`) as `GITHUB_TOKEN` to avoid the 60 req/hr unauthenticated GitHub limit during live connects.
5. Quick preflight check:
   ```bash
   python scripts/smoke_test.py --spawn-local
   ```

---

## 2. 7-Minute Live Walkthrough Script

| Time | Surface | Presenter Actions & Narration |
|---|---|---|
| **0:00 – 1:15** | **Landing Page (`/`), Hero Scan Demo & Playground** | Point out that PipelineGuard is not a wrapper around a single linter: it inspects CI/CD workflows, secret patterns, and build artifact hashes before release.<br>• Click **`Show fix`** on the Hero workflow card: note the risk score dropping as `PG-WF-001` (`${{ github.event.* }}` shell injection) and `PG-WF-019` (unpinned action tag) resolve.<br>• Scroll briefly to the **Playground** (`/#playground`) and **Rules Catalog** (`/#rules`) showing all 23 active rules generated from the live registry. |
| **1:15 – 2:30** | **Connect Real Repository (`/app/pipelines`)** | Open **`Dashboard`** (`/app/pipelines`), click **`Connect repository`**, enter a public GitHub slug (`actions/checkout` or test fixture repo), and show real branch/workflow resolution.<br>• Submit: explain that the backend fetches `.github/workflows/*.yml` (plus `.gitlab-ci.yml`, declarative `Jenkinsfile`, `.circleci/config.yml`) strictly **in memory** (`yaml.safe_load` only, zero code execution), resolves the branch to a pinned commit SHA, runs the workflow + Phase E secret scanner, deduplicates by `(pipeline_id, fingerprint)`, and records a real `PipelineRun` risk score. |
| **2:30 – 4:15** | **Overview & Scoped Triage (`/app` -> `/app/findings`)** | Switch the topbar pipeline selector to the connected repo (note `?pipeline=` URL scoping across every view).<br>• Show the **Needs attention** ranked queue and open a **`CRITICAL`** or **`HIGH`** finding.<br>• Inside the **Finding Drawer**, highlight the **exact file path, line number, commit SHA, and redacted code snippet** clearly separated from static **"Rule guidance (not your code)"**.<br>• Change status from `OPEN` -> `INVESTIGATING` -> `RESOLVED`, trigger the undo toast, and show the timestamp (`LocalTime` with UTC ISO tooltip). |
| **4:15 – 5:15** | **Audit Trail & Incidents (`/app/audit`, `/app/incidents`)** | Open **`Audit log`** (`/app/audit`) to show the append-only transition trail (`previous_status -> new_status`, `actor`, `reason`, timestamp).<br>• Explain rescan reconciliation: fixed findings auto-resolve on next commit SHA scan (`not found in scan <sha>`) while preserving human triage decisions. |
| **5:15 – 6:15** | **Secrets & Artifact Verifier (`/app/secrets`, `/app/artifacts`)** | Open **`Secrets`** to show Gitleaks severity mapping and masked snippet enforcement (raw credential bytes are never stored in telemetry).<br>• Open **`Artifacts`**: click **`Compute hash from input`**, click **`Verify digest`** (verified pass seal), then change one hex character and re-verify to demonstrate fail-closed **`CRITICAL` tamper mismatch**. |
| **6:15 – 7:00** | **Settings > About (`/app/settings`) & Architecture Honesty** | Scroll to **`Settings > About`**: show live build version (`1.0.0`), Git commit SHA, database backend, and active modules read from runtime configuration (`workflow_scanning`, `secrets_detection`, `artifact_hash_verification`, `audit_log`, plus `slack_alerts` / `github_token` when configured).<br>• Close by stating what is active by default vs. optional (`access_control`, `response` dry-run automation, Vault/Cosign CLI modules). |

---

## 3. Reviewer Q&A (15 Anticipated Technical Questions — Verified Answers)

1. **How is PipelineGuard different from existing tools like Dependabot or SonarQube?**
   Dependabot tracks package dependency CVEs and SonarQube analyzes application source code. PipelineGuard specifically targets CI/CD supply-chain configuration and delivery trust boundaries: GitHub Actions workflow injection (`PG-WF-001..003`), pwn-request `pull_request_target` triggers (`PG-WF-006`), mutable tag pinning (`PG-WF-019`), secret leaks in pipeline output/logs, and SHA-256 build artifact integrity in one unified console and audit trail.
2. **Does it actually scan connected repositories, or is the dashboard static sample data?**
   It performs real scans. `PIPELINEGUARD_DEMO_MODE` defaults to `false`; any connected repository triggers `backend/app/services/repo_scanner.py` to fetch workflows at a pinned commit SHA, scan in memory (`yaml.safe_load`), mask secrets (`redact_secret_text`), deduplicate by `(pipeline_id, fingerprint)`, and persist real `SecurityEvent` and `PipelineRun` rows. Sample workflows only appear on the public Landing Page (`/`), verified isolated by `verifyBundleIsolation.mjs`.
3. **Is there any risk of RCE when scanning untrusted YAML or Jenkinsfiles from arbitrary repos?**
   No fetched repository code or Groovy/Bash is ever executed. GitHub Actions, GitLab, CircleCI, and Tekton YAML files are parsed strictly with `yaml.safe_load` under byte (`256 KiB` per file, `1 MiB` total, max `25` files) and YAML alias/depth bounds. `Jenkinsfile` scanning uses a restricted tokenizer on declarative blocks with zero Groovy evaluation.
4. **How do you prevent SSRF when users paste repository URLs?**
   `backend/app/services/github_client.py` rejects client-supplied raw URLs, parses strictly `owner/repo` regex slugs (`[\w.-]+`), enforces HTTPS + an upstream host allowlist (`PIPELINEGUARD_ALLOWED_HOSTS` / `PIPELINEGUARD_GITHUB_ALLOWED_HOSTS`, default `api.github.com`), disables redirects (`follow_redirects=False`), rejects private IPs/userinfo (`@`), and bounds response payload sizes (`256 KiB`).
5. **What happens if two operators click "Rescan" at the same time on the same repository?**
   `backend/app/services/repo_scanner.py` enforces a thread-safe per-pipeline single-flight lock (`_INFLIGHT_PIPELINES`), and `POST /api/pipelines/{id}/scan` skips re-queueing while `last_scan_status` is `queued` or `running`. On server crash/restart, `recover_stale_pipeline_scans()` clears interrupted jobs cleanly so users can retry.
6. **If a repository fixes a vulnerability and re-scans, does it wipe the audit history?**
   No. Findings are keyed by `(pipeline_id, fingerprint)`. Unseen open findings transition to `RESOLVED` with an append-only `AuditLog` entry (`reason="not found in scan <sha>"`). Any status explicitly set by a human operator (such as `FALSE_POSITIVE` or `INVESTIGATING`) is preserved rather than overwritten.
7. **How are secret values protected if a secret scanner triggers during CI log or repo scans?**
   Both `security/secrets/scanner.py` and Phase E `LogEnvScanner` / `sanitize_code_snippet` mask raw credential bytes before storage, logging, HTTP response, or Slack alert dispatch, storing only salted HMAC-SHA256 dedup fingerprints and redacted previews (capped at 512 chars).
8. **Is user authentication implemented for production, or is loopback open access left on?**
   In production (`PIPELINEGUARD_ENV=production`), `backend/app/config.py` **refuses to start** if `PIPELINEGUARD_LOOPBACK_ACCESS=true`, `PIPELINEGUARD_DEMO_MODE=true`, `PIPELINEGUARD_COOKIE_SECURE=false`, weak/short (`< 32B`) JWT/scanner secrets, missing `$argon2id$` operator password hash, wildcard origins/hosts, or empty `DATABASE_URL` are detected. Sessions use rotating `HttpOnly`, `Secure`, `SameSite=Strict` cookies with CSRF + Origin checks.
9. **What database engines are supported?**
   SQLAlchemy supports SQLite (local/single-host development) and PostgreSQL (`psycopg2-binary`, required for container/Cloud Run production). `python -m backend.app.migrate` runs idempotent additive migrations (`upgrade`, `downgrade --yes`, `purge-demo --yes`) verified against PostgreSQL 16 in CI.
10. **Are RBAC, JIT role elevation, TOTP MFA, Incident Auto-Rollback, and Cloud Registries active by default?**
    No — and we document that transparently in `docs/blueprint_status.md` and `Settings > About`. By default those extended Phase B–F modules (`security/response`, `security/access`, Vault/AWS/Azure KMS backends, Artifactory/Nexus/CodeArtifact adapters) are OFF (`false` / `Library-only` or `Mock-verified`), except core auth, scanning, artifact SHA-256 verification, audit logs, Slack webhooks, and optional RBAC middleware. `Settings > About` strictly displays only active modules in the running instance.
11. **Does PipelineGuard provide multi-tenant user isolation today?**
    No; current scope is a single-operator security console (`DashboardUser`) plus service `ScannerClient` credentials. All dashboard views scope data cleanly by `pipeline_id` and isolate demo rows (`is_demo`), while per-user resource ownership tables remain planned post-v1.0 work.
12. **How are GitHub API rate limits handled?**
    Unauthenticated scans are capped by GitHub at `60 req/hr`; `"Scan all pipelines"` runs sequentially with `PIPELINEGUARD_SCAN_ALL_DELAY_SECONDS` (`0.35s` default), prioritizes unscanned pipelines, and aborts cleanly on HTTP `429` surfacing clear guidance to configure a read-only `GITHUB_TOKEN`.
13. **What supply-chain security controls protect PipelineGuard itself?**
    Pinned GitHub Actions commit SHAs (`22/22`), base Docker image `@sha256:` digests, non-root `read_only` containers, `pip-audit` + `npm audit` (0 high/critical CVEs), full-history Gitleaks secret scanning, Trivy container scanning, CycloneDX SBOM generation, and a dogfood self-scan on `.github/workflows`.
14. **Why aren't eBPF kernel syscall monitoring or live GitLab/Jenkins webhook listeners claimed as completed?**
    In line with the blueprint verification policy (`docs/blueprint_status.md`), static multi-CI adapters work via `--ci-adapters`, whereas `security/ci/telemetry.py` webhook handlers have mock-verified unit tests without an HTTP route, and kernel eBPF tracing is explicitly out of v1.0 scope.
15. **How can we verify a fresh third-party deployment in under 2 minutes?**
    Run `python scripts/preflight.py --check-db` against the production env file, apply migrations via `python -m backend.app.migrate upgrade`, launch the app, and run `python scripts/smoke_test.py --base-url <origin>` (plus `scripts/smoke_deploy.py` against two public GitHub repos).
