# PipelineGuard (`[PRJ-30]`) — Blueprint Status & Verification Matrix

**Audit Date:** 2026-12-11  
**Blueprint CI Baseline (`main` @ `blueprint-final`):** https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122 (`12/12` jobs `completed | success`, including live Vault dev container & live Cosign keyed sign/verify) | https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612 (`10/10`)  
**Local Branch Updated (`fix/real-findings` — Pending Push & CI):** Real GitHub CI scan-on-connect & rescan reconciliation (`repo_scanner.py`), demo isolation (`is_demo` + `PIPELINEGUARD_DEMO_MODE=false`), server-side `?pipeline_id=` scoping, and `/app` bundle isolation (`verifyRealFindingsPlaywright.mjs` + `34` local backend tests passing).

---

## 1. Allowed Status Definitions & Strict Roll-Up Rule

Every `[PRJ-30]` requirement, component, technology stack entry, and priority item uses strictly one of these five statuses, ordered from **highest** (`1`) to **lowest** (`5`):

| Rank | Status | Definition |
|---|---|---|
| 1 *(Highest)* | **`Implemented`** | Runs end-to-end for real in this repository with passing local tests (exact test names and file paths cited). |
| 2 | **`CI-verified`** | Executed against real runtime infrastructure or binaries in GitHub Actions only (exact CI run/job URL cited). |
| 3 | **`Mock-verified`** | Verified exclusively against HTTP mocks, stubs, synthetic fixtures, or fake subprocess binaries on `PATH` (mocked dependency explicitly named). |
| 4 | **`Library-only`** | Implemented and unit-tested inside a Python package, but not yet wired into any CLI subcommand or FastAPI HTTP route. |
| 5 *(Lowest)* | **`Partial / Future`** | Partially implemented or not yet built/deployed; the exact missing capability is stated explicitly. |

> **Strict Lowest-Status Roll-Up Invariant:** Every parent row's status in Problems (`Section 3`), Core Components (`Section 4.1`), Technology Stack (`Section 5`), and Priorities (`Section 6`) equals the **lowest** status rank among its blueprint sub-bullets (for example, Component 4 is **`Partial / Future`** because `JitElevationService` and `MfaService` have `Library-only` tests with no exposed HTTP routes yet). Atomic component capabilities appear individually in `Section 4.2` so implemented, CI-verified, mock-verified, library-only, and partial items remain cleanly visible.

---

## 2. Matrix Summary (Counts per Status — Matches Sections 3, 4, 5 & 6)

| Matrix Section | Implemented | CI-verified | Mock-verified | Library-only | Partial / Future | Total Rows |
|---|---:|---:|---:|---:|---:|---:|
| `[PRJ-30]` Problems (1–5) (`Section 3`) | 0 | 0 | 0 | 0 | 5 | **5** |
| `[PRJ-30]` Core Components (1–5) (`Section 4.1`) | 0 | 0 | 1 | 0 | 4 | **5** |
| Component Sub-Capabilities (`Section 4.2`) | 5 | 2 | 2 | 5 | 1 | **15** |
| `[PRJ-30]` Technology Stack Items (`Section 5`) | 4 | 5 | 1 | 6 | 4 | **20** |
| `[PRJ-30]` Priority Deliverables (`Section 6`) | 0 | 0 | 1 | 0 | 4 | **5** |
| **Total Verified Matrix Rows** | **9** | **7** | **5** | **11** | **18** | **50** |

---

## 3. `[PRJ-30]` Problem Statement Roll-Up Matrix (Problems 1–5)

| Problem | Lowest Roll-Up Status | Highest / Intermediate Verified Sub-Bullets | Lowest Sub-Bullet Driving Status |
|---|---|---|---|
| **Problem 1: Workflow Injection Attacks** *(untrusted PR/issue triggers, unsanitized shell interpolation)* | **`Partial / Future`** | GitHub Actions AST & `PG-WF-001`..`023` **`Implemented`** (**383 passed**, `97.46%` cov in [`security/workflow/tests/`](file:///d:/pipelineguard/security/workflow/tests/)); Multi-CI static fixtures **`Mock-verified`** (`test_ci_adapters.py`). | Runtime telemetry webhook route is `Library-only`; cross-file env/matrix indirection (`evasion_13..15`) & live non-GitHub runner execution are **`Partial / Future`**. |
| **Problem 2: Pipeline Secrets Exposure** *(secrets in logs/env, rotation, access control)* | **`Partial / Future`** | `LogEnvScanner` & API ingest redaction **`Implemented`** (`test_log_scanner.py`, `test_security_event_redaction_and_optional_ingest_log_scan`); Gitleaks CLI `v8.30.1` ([job 149802902318](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802902318): **35 passed**) & live `hashicorp/vault:1.18.3` dev container ([job 149802902259](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802902259)) **`CI-verified`**. | AWS/Azure KMS are `Mock-verified`/`Library-only`; `RotationWorkflow` lacks FastAPI HTTP routes (**`Library-only`** / **`Partial / Future`**). |
| **Problem 3: Artifact Poisoning** *(tampered outputs, integrity verification & signing)* | **`Partial / Future`** | Chunked SHA-256 (**70 passed** CI [job 149802902262](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802902262)), Ed25519, and SLSA v0.2/v1 verifier **`Implemented`**; live `cosign v2.4.1` keyed sign/verify ([job 149802903293](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802903293)) **`CI-verified`**. | Keyless Cosign OIDC remains `Mock-verified`; Artifactory/Nexus/CodeArtifact adapters have no CLI subcommands (`Library-only`) and no live registry test (**`Partial / Future`**). |
| **Problem 4: Supply Chain Integration** *(third-party plugins/actions & dependencies)* | **`Partial / Future`** | `PG-WF-019` SHA pinning & `PG-WF-020` **`Implemented`** (`test_detector_supply_chain.py`); Multi-CI fixtures **`Mock-verified`**. | CycloneDX SBOM & OSV vulnerability vetting ([`security/ci/vetting.py`](file:///d:/pipelineguard/security/ci/vetting.py)) are `Library-only` (no CLI/API wiring) and live multi-CI runner execution is **`Partial / Future`**. |
| **Problem 5: Visibility and Auditing** *(execution visibility, forensic audit logs)* | **`Partial / Future`** | SQLite ORM, real GitHub scan-on-connect/rescan (`repo_scanner.py`), `?pipeline_id=` server scoping, demo isolation (`is_demo`), atomic `AuditLog`, Slack alerts, `/metrics`, redacted JSON logging, Forensics zip & Gatehouse v2 UI (`22` Vitest + `88` visual / R9 Playwright+axe checks) **`Implemented`**; Postgres 16 CI **`CI-verified`**. | Live webhook ingestion ([`security/ci/telemetry.py`](file:///d:/pipelineguard/security/ci/telemetry.py)) has no FastAPI route (`Library-only`); multi-tenant per-user pipeline ownership & ELK/Datadog observability remain **`Partial / Future`**. |

---

## 4. `[PRJ-30]` Core Components Breakdown

### 4.1 Component-Level Roll-Up Matrix (Strict Lowest Sub-Bullet Status)

| Component | Lowest Roll-Up Status | Sub-Bullet Summary & Exact Missing Pieces |
|---|---|---|
| **Component 1: Workflow Monitoring Engine** | **`Partial / Future`** | Static GitHub Actions AST **`Implemented`**; Multi-CI adapters **`Mock-verified`**; Webhook/telemetry & CycloneDX/OSV **`Library-only`**; live FastAPI webhook route & kernel/eBPF resource/syscall tracing **`Partial / Future`**. |
| **Component 2: Secrets Protection Engine** | **`Partial / Future`** | Streaming `LogEnvScanner` **`Implemented`**; Gitleaks CLI & live Vault dev container **`CI-verified`**; AWS/Azure KMS **`Mock-verified`**; `RotationWorkflow` **`Library-only`** (no HTTP rotation endpoint); live AWS/Azure KMS execution **`Partial / Future`**. |
| **Component 3: Artifact Integrity Engine** | **`Partial / Future`** | SHA-256 CLI/Web Crypto, Ed25519 signing & SLSA v0.2/v1 provenance CLI **`Implemented`**; live `cosign v2.4.1` keyed sign/verify **`CI-verified`**; Artifactory/Nexus/CodeArtifact adapters **`Library-only`** / **`Mock-verified`**; live registries & keyless OIDC **`Partial / Future`**. |
| **Component 4: Access Control Layer** | **`Partial / Future`** | Argon2id/JWT auth, RBAC middleware & access audit logs **`Implemented`** *(single-operator `DashboardUser` model; no per-user pipeline ownership columns yet)*; `JitElevationService` & `MfaService` tested in `security/access/tests/` as **`Library-only`** with no FastAPI HTTP endpoints exposed (**`Partial / Future`**). |
| **Component 5: Incident Response Orchestration** | **`Mock-verified`** | CI `BLOCK` exits, Slack webhook alerts, rule remediations & SHA-256 `ForensicCollector` zip **`Implemented`**; `GitHubActionsProvider` (`cancel_run`, `disable_workflow`) & `RollbackAction` wired via G0 `--response` and **`Mock-verified`** (`httpx.MockTransport`). |

### 4.2 Granular Component Sub-Capability Matrix (`15` Rows)

| ID | Component Sub-Capability | Status | Cited File Paths & Passing Test Names / Notes |
|---|---|---|---|
| `C1.1` | GitHub Actions AST Parser & Detectors (`PG-WF-001`..`023`) | **`Implemented`** | **383 passed** (`97.46%` cov) in [`security/workflow/tests/`](file:///d:/pipelineguard/security/workflow/tests/) (`test_parser.py`, `test_detector_injection.py`, `test_detector_supply_chain.py`, `test_detector_modification.py`, `test_performance.py`, `test_redos.py`). |
| `C1.2` | Multi-CI Static Adapters (GitLab, Jenkins, CircleCI, Tekton) | **`Mock-verified`** | Wired to `scan --ci-adapters` & API `platform=auto`; tested against static fixture files in [`security/ci/tests/test_ci_adapters.py`](file:///d:/pipelineguard/security/ci/tests/test_ci_adapters.py) (`test_gitlab_ci_rules_and_normalized_shell_detection`, `test_jenkinsfile_declarative_and_unsupported_groovy_constructs`, `test_circleci_rules_and_normalized_detection`, `test_tekton_task_and_pipeline_multidoc_detection`). |
| `C1.3` | Runtime Log & Webhook Anomaly Telemetry (`security/ci/telemetry.py`) | **`Library-only`** | Unit-tested via `httpx.MockTransport` & synthetic HMAC payloads in [`security/ci/tests/test_telemetry.py`](file:///d:/pipelineguard/security/ci/tests/test_telemetry.py) (`test_webhook_hmac_replay_and_timestamp_checks`, `test_github_telemetry_client_mock_transport`, `test_telemetry_redaction_and_anomaly_boundaries`); no FastAPI webhook listener route. |
| `C1.4` | CycloneDX SBOM & OSV Vulnerability Vetting (`security/ci/vetting.py`) | **`Library-only`** | Unit-tested via `httpx.MockTransport` & synthetic SBOMs in [`security/ci/tests/test_vetting.py`](file:///d:/pipelineguard/security/ci/tests/test_vetting.py) (`test_cyclonedx_round_trip_and_malformed_limits`, `test_pinned_sha_and_osv_coordinates_only_plus_offline_fallback`); not wired into CLI/API. |
| `C1.5` | Live Runner Kernel / eBPF CPU & Syscall Monitoring | **`Partial / Future`** | Out of static/API scope; zero eBPF or OS syscall tracer implemented. |
| `C2.1` | Streaming Log/Env Scanner & API Ingest Scan | **`Implemented`** | Wired into `POST /api/events` (`PIPELINEGUARD_INGEST_SCAN_ENABLED`); verified in [`security/secrets/protection/tests/test_log_scanner.py`](file:///d:/pipelineguard/security/secrets/protection/tests/test_log_scanner.py) & `test_security_event_redaction_and_optional_ingest_log_scan` ([`backend/tests/test_g1_migrations_and_integrations.py`](file:///d:/pipelineguard/backend/tests/test_g1_migrations_and_integrations.py#L244)). |
| `C2.2` | Gitleaks CLI Wrapper & 4+3 Secret Masking | **`CI-verified`** | **35 passed, 0 skipped** on Ubuntu CI with `gitleaks v8.30.1` ([job 149790246309](https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612/job/149790246309)); `23 passed, 12 skipped` locally without Windows `gitleaks.exe`. |
| `C2.3` | Vault (CI live), AWS/Azure KMS & Rotation Workflow | **`Library-only`** | `VaultSecretsBackend` passed live `rotate -> read_metadata (v1/v2) -> revoke` against `hashicorp/vault:1.18.3` ([job 149802902259](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802902259)); AWS/Azure & `RotationWorkflow` remain tested via mocks (`test_backends.py`, `test_rotation_workflow.py`) without FastAPI HTTP routes. |
| `C3.1` | Chunked SHA-256, Local Ed25519 Signing & SLSA Provenance CLI | **`Implemented`** | `69 passed, 1 skipped` locally (`70 passed` Ubuntu CI [job 149790246471](https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612/job/149790246471)), plus `test_ed25519_sign_verify_tamper_wrong_key_replay_and_garbage`, `test_v1_and_v02_provenance_levels_computed_strictly_from_evidence` & `test_artifact_cli_flag_off_equivalence_and_integrity_hooks`. |
| `C3.2` | Sigstore Cosign Signing Backend (`CosignSigner`) | **`CI-verified`** | Wired into `artifact_cli.py verify --signer-backend cosign`; live `cosign v2.4.1` keyed sign, verify & tamper fail-closed check passed in [job 149802903293](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802903293) (`test_optional_live_cosign_keyed_sign_verify_and_tamper`). *(Keyless OIDC mode remains `Mock-verified`.)* |
| `C3.3` | Artifactory / Sonatype Nexus / AWS CodeArtifact Registry Adapters | **`Library-only`** | Tested via `httpx.MockTransport` in [`security/artifacts/integrity/tests/test_registries.py`](file:///d:/pipelineguard/security/artifacts/integrity/tests/test_registries.py) (`test_registry_upload_fetch_verify_and_immutability_checks[...]`); not wired into `artifact_cli.py` or backend API. |
| `C4.1` | Hardened Backend Auth, RBAC Middleware & Access Audit Logs | **`Implemented`** | Verified in [`backend/tests/test_api_security.py`](file:///d:/pipelineguard/backend/tests/test_api_security.py), [`security/access/tests/test_rbac.py`](file:///d:/pipelineguard/security/access/tests/test_rbac.py), [`test_access_audit_and_equivalence.py`](file:///d:/pipelineguard/security/access/tests/test_access_audit_and_equivalence.py), & `test_access_middleware_mounted_only_when_enabled` (`integrations.py` **98%** cov). |
| `C4.2` | Time-Boxed JIT Role Grants & Encrypted TOTP MFA (`jit.py`, `mfa.py`) | **`Library-only`** | Migrations & services verified in [`security/access/tests/test_jit.py`](file:///d:/pipelineguard/security/access/tests/test_jit.py) (`test_jit_expiry_boundary_and_revocation_enforced`) & [`test_mfa.py`](file:///d:/pipelineguard/security/access/tests/test_mfa.py) (`test_totp_replay_protection_clock_skew_and_recovery_codes`); no FastAPI HTTP endpoints exposed yet. |
| `C5.1` | CI Exit Block, Slack Webhook Alerts, Policy & SHA-256 Forensics Zip | **`Implemented`** | Verified in `test_slack_notifications.py`, `test_forensics_dry_run_writes_immutable_hashed_bundle_without_network`, `test_audit_logger_writes_existing_tables_and_reuses_slack_notifier`, and `test_workflow_cli_ci_adapters_and_response_hooks_enabled`. |
| `C5.2` | GitHub Actions Cancel Run, Disable Workflow & Release Rollback API | **`Mock-verified`** | Wired via `--response` G0 hook (`dry_run=true` default); tested via `httpx.MockTransport` in [`security/response/tests/test_providers.py`](file:///d:/pipelineguard/security/response/tests/test_providers.py) (`test_cancel_and_disable_success_and_ghes_base_url`, `test_rollback_deployments_and_workflow_dispatch_modes`). |

---

## 5. `[PRJ-30]` Technology Stack Matrix (`20` Rows, Strict Lowest-Sub-Bullet Status)

| Blueprint Category | Blueprint / Extended Stack Item | Lowest Roll-Up Status | Verified Scope & Cited Evidence / Exact Limitation |
|---|---|---|---|
| **Core Backend** | Python 3.11 + FastAPI (`backend/`) | **`Implemented`** | FastAPI `0.142.2`, Starlette `1.7.0`, Pydantic `2.13.5`; hardened GitHub repo scan-on-connect & `?pipeline_id=` scoping; **`34 passed, 1 skipped`** locally (`92.31%` cov on new/updated modules) & `28 passed` on prior `blueprint-final` Postgres CI ([`backend/tests/`](file:///d:/pipelineguard/backend/tests/)). |
| **Core Backend** | Go / Java (Spring Boot) / Django / Flask | **`Partial / Future`** | Not implemented; consolidated on Python 3.11 + FastAPI. |
| **Frontend (UI)** | React 19 + TypeScript 7 + Vite 8 + Tailwind v4 | **`Implemented`** | [`dashboard/`](file:///d:/pipelineguard/dashboard/): **22 passed** (`8` Vitest files), `vite build` (`2,859` modules), `/app` bundle isolation verified (`verifyBundleIsolation.mjs`), plus **`verifyRealFindingsPlaywright.mjs`** (`0` axe WCAG violations) & `88` visual gate checks on `blueprint-final`. |
| **CI/CD Integration** | GitHub Actions *(static AST + self-CI + telemetry client)* | **`Library-only`** | Workflow AST `Implemented` (`383 passed`), self-CI green; `GitHubTelemetryClient` (`security/ci/telemetry.py`) has no FastAPI webhook route (**`Library-only`** & `Mock-verified`). |
| **CI/CD Integration** | GitLab CI / Jenkinsfile / CircleCI / Tekton | **`Mock-verified`** | Static adapters (`security/ci/adapters.py`) wired to `scan --ci-adapters`; verified on synthetic config fixtures (`test_ci_adapters.py`), no live runners. |
| **Secrets Management** | HashiCorp Vault | **`CI-verified`** | `VaultSecretsBackend` (`backends.py`) passed live `rotate -> read_metadata (v1/v2) -> revoke` against `hashicorp/vault:1.18.3` in [job 149802902259](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802902259) (`test_optional_vault_dev_container_integration` PASSED). |
| **Secrets Management** | AWS Secrets Manager | **`Library-only`** | `AwsSecretsManagerBackend` (optional `boto3`) tested via `unittest.mock` (`test_backends.py`); not wired to HTTP/CLI routes. |
| **Secrets Management** | Azure Key Vault | **`Library-only`** | `AzureKeyVaultBackend` (optional `azure-*`) tested via `unittest.mock` (`test_backends.py`); not wired to HTTP/CLI routes. |
| **Artifact Storage** | JFrog Artifactory | **`Library-only`** | `ArtifactoryAdapter` (`registries.py`) tested via `httpx.MockTransport` (`test_registries.py`); no CLI upload/fetch wiring. |
| **Artifact Storage** | Sonatype Nexus | **`Library-only`** | `NexusAdapter` (`registries.py`) tested via `httpx.MockTransport` (`test_registries.py`); no CLI upload/fetch wiring. |
| **Artifact Storage** | AWS CodeArtifact | **`Library-only`** | `CodeArtifactAdapter` (`registries.py`) tested via `httpx.MockTransport` (`test_registries.py`); no CLI upload/fetch wiring. |
| **Artifact Signing** | Sigstore Cosign | **`CI-verified`** | `CosignSigner` wired to `artifact_cli.py verify --signer-backend cosign`; live `cosign v2.4.1` keyed sign/verify & tamper check passed in [job 149802903293](https://github.com/jeevanL16/pipelineguard/actions/runs/48731875122/job/149802903293) *(keyless OIDC remains `Mock-verified`; Ed25519 & SLSA provenance CLI are `Implemented`)*. |
| **Monitoring** | Prometheus `/metrics` | **`Implemented`** | Token-protected `/metrics` (`observability.py`) + [`deploy/docker/prometheus.yml`](file:///d:/pipelineguard/deploy/docker/prometheus.yml); verified in `test_metrics_disabled_by_default_and_protected_when_enabled`. |
| **Monitoring** | Structured JSON Logging & Grafana Compose Config | **`CI-verified`** | `RedactingJsonFormatter` `Implemented` (`test_structured_json_logging_with_phase_e_redaction`); Grafana service validated via `docker compose config --quiet` ([job 149790246234](https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612/job/149790246234)). |
| **Monitoring** | ELK Stack & Datadog | **`Partial / Future`** | Omitted; JSON stdout logging can feed external shippers later. |
| **Database** | SQLite (Default) | **`Implemented`** | SQLAlchemy `2.1.2` default DB, auto-upgraded via startup preflight (`ensure_g1_schema_preflight` applying G1 + R2 `is_demo`/scan-state migrations) & `python -m backend.app.migrate` (`upgrade`, `downgrade`, `purge-demo`). |
| **Database** | PostgreSQL (`psycopg2-binary`) | **`CI-verified`** | Upgrade, downgrade (`--yes`), and pre-G1 preflight executed against `postgres:16-alpine` ([job 149790246251](https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612/job/149790246251): **28 passed, 0 skipped**). |
| **Database** | MongoDB & TimescaleDB | **`Partial / Future`** | Not implemented; all relational & audit storage uses SQLAlchemy (SQLite / PostgreSQL). |
| **Containers** | Docker & Docker Compose | **`CI-verified`** | Pinned `@sha256:` Dockerfiles (`hadolint` clean), `docker compose config --quiet`, and live `/api/health` + `/healthz` smoke tests green in [job 149790246234](https://github.com/jeevanL16/pipelineguard/actions/runs/48728024612/job/149790246234). |
| **Orchestration** | Podman & Kubernetes | **`Partial / Future`** | `deploy/k8s/*.yaml` validated with `kubeconform -strict` (`9/9` valid in CI `48728024612`); live `kubectl apply` cluster smoke test & `Podman` remain **`Partial / Future`**. |

---

## 6. `[PRJ-30]` Priority Deliverables Roll-Up Matrix (`5` Rows)

| Priority | Deliverable | Lowest Roll-Up Status | Exact Sub-Capability Roll-Up Justification |
|---|---|---|---|
| **High** | **Workflow Monitoring Engine** *(C1)* | **`Partial / Future`** | `C1.1` `Implemented`, `C1.2` `Mock-verified`, `C1.3` & `C1.4` `Library-only`, `C1.5` (live kernel/eBPF tracing & webhook HTTP route) `Partial / Future`. |
| **High** | **Secrets Protection Engine** *(C2)* | **`Partial / Future`** | `C2.1` `Implemented`, `C2.2` & Vault dev container `CI-verified`, AWS/Azure & `RotationWorkflow` `Mock-verified`/`Library-only`; live cloud KMS execution & HTTP rotation route remain `Partial / Future`. |
| **High** | **Artifact Integrity Engine** *(C3)* | **`Partial / Future`** | `C3.1` `Implemented`, `C3.2` keyed Cosign `CI-verified`, `C3.3` `Library-only`; keyless Cosign & live registry server verification remain `Partial / Future`. |
| **Medium** | **Access Control Layer** *(C4)* | **`Partial / Future`** | `C4.1` `Implemented`, `C4.2` (`JitElevationService` & `MfaService`) `Library-only` (unit-tested with no FastAPI HTTP routes exposed). |
| **Medium** | **Incident Response Orchestration** *(C5)* | **`Mock-verified`** | `C5.1` `Implemented`, `C5.2` wired to G0 `--response` and `Mock-verified` via `httpx.MockTransport` (awaiting live sandbox GitHub repo execution). |

---

## 7. Real Executed Test Counts Snapshot (2026-12-11)

| Suite | Command / Environment | Passed | Skipped | Failed | Coverage / Verification Scope |
|---|---|---:|---:|---:|---|
| Workflow Security | Local (`python -m pytest security/workflow/tests`) | **383** | 0 | 0 | **97.46%** (`>=90%` gate) |
| Secrets Security (Gitleaks CLI) | Local Windows (`gitleaks` absent) / Prior Ubuntu CI (`v8.30.1`) | **23** (local) / **35** (CI) | 12 (local) / **0** (CI) | 0 | `CI-verified` on `blueprint-final` (`48731875122`) |
| Artifact Hashing Security | Local Windows / Prior Ubuntu CI (POSIX `chmod 0o000`) | **69** (local) / **70** (CI) | 1 (local) / **0** (CI) | 0 | `CI-verified` on `blueprint-final` (`48731875122`) |
| Incident Response (`Phase B`) | Local (`security/response/tests`) | **24** | 0 | 0 | Verified in suite |
| Access Control (`Phase C`) | Local (`security/access/tests`) | **14** | 0 | 0 | Verified in suite *(Single-operator API + RBAC middleware; JIT/MFA library-only)* |
| Artifact Integrity (`Phase D`) | Local (`security/artifacts/integrity/tests`) / Prior CI Cosign | **20** (local) / **21** (CI) | 1 *(Cosign local)* / **0** (CI) | 0 | Live keyed Cosign `CI-verified` (`48731875122`) |
| Secrets Protection (`Phase E`) | Local (`security/secrets/protection/tests`) / Prior CI Vault | **21** (local) / **22** (CI) | 1 *(Docker Vault)* / **0** (CI) | 0 | Live Vault container `CI-verified` (`48731875122`) |
| CI Adapters, Telemetry & Vetting (`Phase F`) | Local (`security/ci/tests`) | **20** | 0 | 0 | Verified in suite |
| G0 Integration Hooks (`Phase G`) | Local (`security/integration/tests`) | **5** | 0 | 0 | `g0_hooks.py` verified |
| Backend API, G1–G4 & R1–R9 Scans | Local SQLite (`34+1 skipped`) / Prior Postgres 16 CI | **34** (local) / **28** (prior CI) | 1 *(Postgres local)* / **0** (prior CI) | 0 | **92.31%** new/updated modules (`integrations.py` **98%**, `repo_scanner.py` **90%**) |
| Dashboard Unit Tests (`Vitest`) | Local (`dashboard/`, `npx vitest run`) | **22** (`8` files) | 0 | 0 | `verifyBundleIsolation.mjs`: 15 `/app` chunks clean |
| Dashboard Playwright + `axe-core` | Local (`verifyRealFindingsPlaywright.mjs` + prior `audit:visual`) | **R9(f) E2E** + **88** views | 0 | 0 | **`0` axe WCAG violations**, **`0` console/page errors** |
