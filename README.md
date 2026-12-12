<div align="center">

<img src="dashboard/public/favicon.svg" alt="PipelineGuard Gate mark" width="56" height="56" />

# PipelineGuard

**Catch risky CI/CD workflow changes, exposed secrets, and tampered build artifacts before they reach production.**

![Python](https://img.shields.io/badge/Python-3.11%2B-0E181D?style=flat-square&logo=python&logoColor=5CC9B0)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-0E181D?style=flat-square&logo=fastapi&logoColor=5CC9B0)
![React](https://img.shields.io/badge/React-19%20%2B%20Vite%208-0E181D?style=flat-square&logo=react&logoColor=5CC9B0)
![Rules](https://img.shields.io/badge/Workflow%20Rules-PG--WF--001..023-0E181D?style=flat-square&color=0B6F5F)
![Workflow Tests](https://img.shields.io/badge/Workflow%20Tests-383%20Passed-0E181D?style=flat-square&color=0B6F5F)

[Live Landing & Playground](#-gatehouse-v2-frontend) · [Architecture](#-architecture) · [Security Scanners](#-security-engines) · [Quick Start](#-quick-start) · [API Reference](#-backend-api)

</div>

---

## Overview

PipelineGuard secures GitHub Actions pipelines end-to-end across three enforcement layers and one unified triage console:

1. **GitHub Actions Workflow Inspection (`PG-WF-001`–`PG-WF-023` + `PG-WF-900`/`901`)** — Detects script injection via untrusted contexts, `pull_request_target` pwn-request checkouts, `write-all` / missing permissions, unpinned action tags, dangerous shell pipes (`curl | bash`, reverse shells, `eval`, cryptominers), network exfiltration domains, and persistent workflow modifications.
2. **Secret Leak Protection (`security/secrets`)** — Wraps Gitleaks rules with PipelineGuard's fail-closed severity policy (`private-key`, `aws-access-token`, `github-pat`, `stripe-access-token`, high-entropy API keys) while masking secret bytes before telemetry leaves the runner.
3. **Artifact Integrity Verification (`security/artifacts`)** — Fail-closed chunked SHA-256 verification against independent expected hashes, generating `CRITICAL` tamper findings on mismatch and verified seals on match.
4. **Gatehouse (v2) Web Platform (`dashboard/`)** — An evidence-first frontend pairing a public interactive **Landing Page + Browser YAML Playground** (`/`) with an **Operations Dashboard** (`/app/*`) backed by FastAPI + SQLite/PostgreSQL.

---

## Architecture

```mermaid
flowchart LR
  Repo["GitHub Repository (.github/workflows/*.yml)"] --> WF["Workflow Engine (PG-WF-001..023)"]
  Repo --> SEC["Secrets Engine (Gitleaks Policy)"]
  Art["Build Artifact + Expected Hash"] --> VER["Artifact Verifier (SHA-256)"]

  WF --> INT["Integration Adapters (security/integration)"]
  SEC --> INT
  VER --> INT

  INT -->|"Bearer Token HTTP/JSON"| API["FastAPI REST API (backend/app)"]
  API --> DB[("SQLite / PostgreSQL + AuditLog")]

  API <-->|"TanStack Query + Zod"| UI["Gatehouse Console (/app/*)"]
  RulesTS["Shared TS Rule Engine (dashboard/src/rules)"] --> Landing["Public Hero Scan & Browser Playground (/)"]
  RulesTS --> UI
```

---

## Gatehouse (v2) Frontend

Gatehouse uses dark blue-gray and light themes, a teal accent, and self-hosted Inter and JetBrains Mono. Findings use severity shapes, text labels, and color. Shared tokens and surfaces live in [the dashboard styles](dashboard/src/styles/).

| Surface | Route | Highlights |
|---|---|---|
| **Hero Scan Demo & Playground** | `/` | YAML inspection with scan progress, a browser-computed verification digest, and a Web Worker for larger workflows. |
| **Architecture, Incidents & Rules** | `/#architecture`, `/#incidents`, `/#rules` | Connected, keyboard-operable flow graphs, a guard simulation, sample scan evidence, and the scanner rules catalog. |
| **Dashboard Preview (CSS 3D)** | `/#preview` | Three Playwright-captured light/dark `/app` screenshots arranged in `perspective: 1200px` CSS 3D depth layers (`animation-timeline: view()`) with keyboard-focusable hotspots. |
| **Overview** | `/app` | Ranked **"Needs attention"** queue (severity first, then oldest open finding), stacked severity posture bar, plain-text stats, single-series Recharts risk chart with gate threshold, and first-run onboarding when 0 pipelines exist. |
| **Findings & Evidence Drawer** | `/app/findings` | URL-synced severity/status filter chips, `@tanstack/react-table` sticky headers, `28/36/44px` density persistence, `j`/`k`/`Enter`/`Escape` keyboard nav, slide-out YAML evidence + diff drawer, `useOptimistic` updates inside `startTransition`, and 6-second **Undo** toasts. |
| **Incidents, Workflows & Secrets** | `/app/incidents`, `/workflows`, `/secrets` | High/critical active triage workspace, full filterable 23-rule catalog, and masked secret findings + Gitleaks severity table. |
| **Artifacts Verifier** | `/app/artifacts` | Browser-side SHA-256 verification with a result seal and session history. |
| **Pipelines & Real Repository Scans** | `/app/pipelines` | Connects GitHub repositories (`owner/repo`), flags duplicates, triggers bounded in-memory CI workflow + secret scans on connect or manual rescan, and surfaces real `last_scan_status`, commit SHA, or `"No CI files found"` / GitHub API errors. |
| **Runs, Audit log & Settings** | `/app/runs`, `/app/audit`, `/app/settings` | Scoped `?pipeline=` execution telemetry, immutable status-transition + auto-resolve audit trail (`reason`), API diagnostics, theme preferences, and operator sign-in and sign-out. |
| **Command Palette** | `Ctrl+K` / `⌘K` | `cmdk` dialog searching Recent items, Findings, Pipelines, Pages, and Quick Actions. |

---

## Security Engines

<details>
<summary><strong>1. Workflow Security Rules (PG-WF-001 to PG-WF-023)</strong> — Click to expand categories</summary>

| Category | Rules | Targets |
|---|---|---|
| **Injection** | `PG-WF-001`, `PG-WF-002`, `PG-WF-003` | Untrusted `${{ github.event.* }}` interpolation in `run:`, `actions/github-script`, and `GITHUB_ENV`/`GITHUB_OUTPUT`/`GITHUB_PATH` writes |
| **Permissions** | `PG-WF-004`, `PG-WF-005`, `PG-WF-006`, `PG-WF-007` | Missing `permissions:`, `write-all` / broad write scopes, `pull_request_target` + head checkout pwn-requests, `secrets: inherit` |
| **Commands** | `PG-WF-008`–`PG-WF-011`, `PG-WF-021`–`PG-WF-023` | `curl\|bash`, `base64 -d\|sh`, `eval`, reverse shells, echoed secrets / `set -x`, unverified `chmod +x`, cryptominers |
| **Network** | `PG-WF-012`–`PG-WF-015` | Raw IP downloads, C2/exfiltration webhooks (`ngrok`, `webhook.site`, `pastebin`), plain `http://`, `curl -k`/`--insecure` |
| **Persistence** | `PG-WF-016`, `PG-WF-017`, `PG-WF-018` | Runtime writes to `.github/workflows/`, `git push` with `GITHUB_TOKEN`, unattended `schedule:` workflows |
| **Supply Chain** | `PG-WF-019`, `PG-WF-020` | Unpinned mutable tags (`@v3` instead of 40-char SHA), `actions/checkout` without `persist-credentials: false` |
| **Parser / System** | `PG-WF-900`, `PG-WF-901` | Malformed YAML indentation/structure, file/depth/node limits, isolated detector errors |

</details>

- **Secrets Scanner ([security/secrets/](security/secrets/)):** Maps Gitleaks rule IDs to `CRITICAL` (`private-key`) and `HIGH` (`aws-access-token`, `github-pat`, `github-fine-grained-pat`, `stripe-access-token`, `generic-api-key`) with `BLOCK` enforcement and raw token redaction.
- **Artifact Verifier ([security/artifacts/](security/artifacts/)):** Constant-time comparison (`hmac.compare_digest`) of calculated SHA-256 digests against trusted external references or `sha256sum` files; emits structured `artifact_tampering` events on mismatch.

> **Test Fixtures Notice:** Files under [`security/workflow/labs/`](security/workflow/labs/) and [`security/secrets/test/samples/`](security/secrets/test/samples/) contain **intentionally vulnerable workflows and synthetic dummy secret samples** used strictly for automated scanner regression tests. Do not deploy them directly or treat hits in those paths as live exposure.

---

## Project Structure

```text
pipelineguard/
├── backend/
│   ├── app/
│   │   ├── models/              # Pipeline, PipelineRun, SecurityEvent, AuditLog
│   │   ├── routes/              # auth, pipelines, pipeline_runs, security_events, audit_logs
│   │   ├── schemas/             # Pydantic validation schemas
│   │   ├── auth.py              # Operator cookies, API bearer credentials, and scanner role
│   │   ├── config.py            # Environment & settings loader
│   │   ├── database.py          # SQLAlchemy session (SQLite / PostgreSQL)
│   │   └── main.py              # FastAPI app & CORS configuration
│   ├── seed.py                  # Realistic initial telemetry seeder
│   └── requirements.txt
│
├── dashboard/                   # Gatehouse (v2) React 19 + TypeScript 7 + Vite 8 + Tailwind v4
│   ├── public/                  # favicon.svg, favicon-critical.svg, fonts/*.woff2, images/preview/*.webp
│   ├── scripts/                 # verifyRules.ts, checkManifest3D.mjs, capturePreviewScreenshots.mjs,
│   │                            # verifyPhaseScenes.mjs, verifyPhase7Full.mjs
│   └── src/
│       ├── app/                 # router.tsx (lazy routes), queryClient.ts, theme.tsx
│       ├── features/            # landing (incl. ArchitectureSection, HeroGateSlot), shell, overview, findings,
│       │                        # incidents, workflows, secrets, artifacts, pipelines, runs, audit, settings
│       ├── motion/              # DESIGN.md timing tokens + async LazyMotion domMax provider
│       ├── rules/               # TypeScript rule engine mirroring security/workflow (24 rules + Worker)
│       ├── services/api.ts      # Typed API client with latency metrics & repo metadata fallback
│       ├── styles/tokens.css    # Semantic --pg-* dark & light variables, CSS 3D preview & view() animations
│       ├── iso/                 # Isometric SVG primitives and scenes
│       └── ui/                  # Button, Chip, Kbd, Badge, Seal, Field, Select, Panel, CodePanel,
│                                # Dialog, Drawer, Tabs, Tooltip, ToastProvider, BrandMark
│
├── security/
│   ├── workflow/                # AST/line-aware YAML parser, 23 rules, 6 detectors, SARIF, risk scoring
│   ├── secrets/                 # Gitleaks runner, severity policy, secret masking & event builder
│   ├── artifacts/               # Chunked SHA-256 hasher, fail-closed verifier, tamper events CLI
│   └── integration/             # Scanners -> FastAPI ingestion adapters
│
├── DESIGN.md                    # PipelineGuard Gatehouse (v2) design specification
├── GATEHOUSE_CHECKLIST.md       # Stateful frontend execution checklist & handoff record
├── LIVE_E2E_REPORT.md           # Full live Chrome + API end-to-end verification report
├── FRONTEND_ARCHITECTURE_REPORT.md
└── README.md
```

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **npm**
- **Git** *(optional: PostgreSQL for production DB, Gitleaks CLI for local secret scanning)*

### 1. Clone & Configure Backend

```bash
git clone https://github.com/jeevanL16/pipelineguard.git
cd pipelineguard/backend
```

Copy `.env.example` to `.env` (for quick local testing, SQLite works with zero external setup):

```powershell
# Windows PowerShell
Copy-Item .env.example .env
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header --no-access-log
```

```bash
# macOS / Linux
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header --no-access-log --reload
```

> **Real scans vs. optional demo fixtures:** Demo seed data is OFF by default (`PIPELINEGUARD_DEMO_MODE=false`) so newly connected GitHub repositories only show real in-memory scan results. To populate optional demo fixtures locally, explicitly run `$env:PIPELINEGUARD_DEMO_MODE="true"; python seed.py` (or run `python -m backend.app.migrate purge-demo --yes` to remove demo-tagged rows cleanly).

Backend endpoints are served at `http://127.0.0.1:8000` (OpenAPI Swagger UI at `http://127.0.0.1:8000/docs`).

### 2. Run the Gatehouse Dashboard

In a second terminal from the repository root:

```bash
cd dashboard
npm ci
npm run dev
```

Open **`http://127.0.0.1:5173/`** for the interactive Landing Page & Playground, or **`http://127.0.0.1:5173/app`** for the Operations Dashboard.

### 3. Run Security CLI Modules

```bash
# Scan workflows in this repository
python -m security.workflow .github/workflows/

# Hash and verify a build artifact
cd security/artifacts
python artifact_cli.py hash PATH_TO_FILE
python artifact_cli.py verify PATH_TO_FILE --expected <64_HEX_SHA256>
```

---

## Backend API

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | `GET` | Service health check |
| `/api/test` | `GET` | Frontend-to-backend connectivity verification |
| `/api/auth/login` | `POST` | Sign in as operator. Browser callers request a session cookie and API callers receive an expiring bearer token. |
| `/api/auth/session` | `GET` | Check browser session and local development access |
| `/api/auth/logout` | `POST` | Revoke the browser session |
| `/api/pipelines` | `GET` / `POST` | List monitored repositories (filtered by `is_demo`) or register a repository (`409` on duplicate repo+branch) and queue an initial CI scan |
| `/api/pipelines/{pipeline_id}` | `GET` / `DELETE` | Fetch single pipeline metadata or delete a pipeline and its scoped telemetry |
| `/api/pipelines/{pipeline_id}/scan` | `POST` | Trigger a rate-limited background in-memory CI workflow & secret scan (`202 Accepted`) |
| `/api/runs` | `GET` / `POST` | List (`?pipeline_id=`) or record pipeline execution telemetry |
| `/api/events` | `GET` / `POST` | List (`?pipeline_id=`) or ingest security findings |
| `/api/events/{event_id}/status` | `PATCH` | Transition status (`OPEN`, `INVESTIGATING`, `RESOLVED`, `FALSE_POSITIVE`) + write `AuditLog` |
| `/api/audit-logs` | `GET` | Retrieve append-only status audit trail |

### Production configuration

- Set `PIPELINEGUARD_ENV=production`, `DATABASE_URL`, `PIPELINEGUARD_ALLOWED_HOSTS`, and `PIPELINEGUARD_ALLOWED_ORIGINS`. List exact public hostnames and HTTPS origins. Use a TLS reverse proxy, bind Uvicorn privately, and trust forwarding headers only from your proxy. Use the startup flags shown above to omit the server banner and raw access logs.
- Configure the operator username and an Argon2id password hash in the environment or a secret manager. From `backend/`, run `python -c "from getpass import getpass; from app.auth import hash_password; print(hash_password(getpass()))"` to generate the hash for a password of at least 15 characters. Provision independent random values of at least 32 bytes for the JWT key and scanner token. Rotate any credential copied from an older environment example.
- Install `security/workflow/requirements.txt` into Python 3.11+ for sample generation, then run `npm run build` in `dashboard/` and set `PIPELINEGUARD_SERVE_DASHBOARD=true` to serve the build and API on the same origin. The built-in host serves only the build output and disclosure contact. Browser writes verify the origin and CSRF header. The database has one operator and one scanner role per deployment.
- Configure shared rate limits and TLS at the proxy for multi-worker deployments. Ship the `pipelineguard.audit` logger to your log destination and enable private vulnerability reporting in the GitHub repository for the published security contact.

### Rotate credentials copied from an older example

1. Generate a new operator password and Argon2id hash. Generate independent random JWT and scanner secrets.
2. Replace `PIPELINEGUARD_DASHBOARD_PASSWORD_HASH`, `PIPELINEGUARD_JWT_SECRET`, and `PIPELINEGUARD_SCANNER_API_TOKEN` in the local environment and in every deployment that used the example. Update the scanner token in CI jobs and scanner hosts.
3. Restart the API and sign in with the new password. Verify a scanner submission with the new token and confirm the old sessions and scanner token have stopped working. Keep the new values in a secret manager or a private environment file.

---

## Verification & Test Suites

| Check | Command |
|---|---|
| API authorization, request handling, and scanner suites from the repository root | `python -m pytest -q backend/tests security/workflow/tests security/secrets/tests security/artifacts/tests --no-cov -o "pythonpath=backend ."` |
| Frontend lint, typecheck, tests, and build from `dashboard/` | `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run build` |
| Production dependency audits | `pip-audit -r backend/requirements.txt -r security/workflow/requirements.txt` and `npm --prefix dashboard audit` |
| Preview image generation after building, from `dashboard/` | `node scripts/capturePreviewScreenshots.mjs` |
| Browser interactions, screenshots, axe-core | Run `npm run audit:visual` from `dashboard/` for 88 views or `npm run audit:visual -- --motion` for Chromium, Firefox 159+ and WebKit. Install the browsers with `npx playwright install chromium firefox webkit`. Motion evidence goes in `docs/ui-motion/`. |

To rerun an individual browser, add `--engine=chromium`, `--engine=firefox` or `--engine=webkit` to the motion audit. If Firefox crashes while running axe, `--engine=firefox --screenshots-only` captures the visual checks and records those views as unaudited.

The Gitleaks integration suite requires the Gitleaks binary on `PATH`.

---

## Documentation Index

- [Production Deployment Guide](./docs/DEPLOY.md)
- [Security Policy](./SECURITY.md) & [Changelog](./CHANGELOG.md)
- [Blueprint Status & Evidence Matrix (`[PRJ-30]`)](./docs/blueprint_status.md)
- [Feature Flags, Migrations & Live Verification Runbook](./docs/FEATURE_FLAGS_AND_RUNBOOK.md)
- [Dashboard setup and design tokens](./dashboard/README.md)
- [Gatehouse design reference](./DESIGN.md)
- [Dashboard build tracker](./dashboard/docs/BUILD_TRACKER.md)
- [Workflow security](./docs/workflow-security.md)

---

<div align="center">
<sub>Repository: <a href="https://github.com/jeevanL16/pipelineguard">jeevanL16/pipelineguard</a></sub>
</div>
