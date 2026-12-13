# Changelog

All notable changes to PipelineGuard are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning.

## [1.1.0] - 2026-12-13

### Added
- **Accessible Motion & Connected Flow Graphs (`polish/motion`)**: Replaced static isometric SVGs with connected, keyboard-operable (`ArrowLeft`/`ArrowRight`, `Home`/`End`, slider scrub, Play/Pause) flow graphs (`FlowGraph.tsx`), guard simulation (`#incidents`), and Python-generated sample report & workflow rule catalog (`dashboard/scripts/generate_sample.py` + `src/generated/*.json`).
- **Reduced Motion & Pause Controls (`dashboard/src/motion/`)**: Added user motion pause/resume toggle, automatic pause on hidden tab or scrolled-out viewport, and `prefers-reduced-motion: reduce` support verified at zero running animations.
- **Line-Ending Consistency (`.gitattributes`)**: Enforced LF endings for `dashboard/src/generated/*.json`, `*.sh`, `*.py`, `*.yml`, and `*.yaml` across Windows and Linux checkouts.

### Fixed
- **Firefox 159 Accessibility Compatibility (`LandingPage.tsx`)**: Switched the hero `<section>` accessible name from `aria-labelledby="hero-title"` to explicit `aria-label`, eliminating the Firefox 159 `axe-core` content-process crash without skipping Firefox checks.
- **Cross-Browser Audits**: Verified `176`-view `--motion` audits across Chromium, Firefox 159 (`axeAudited: true`), and WebKit 27.2 (`axeAudited: true`), plus `100/100` Desktop and Mobile Lighthouse Performance & Accessibility scores.

## [1.0.0] - 2026-12-12

### Added
- **Static Workflow Analysis (`security/workflow`)**: AST/line-aware GitHub Actions parser and rules `PG-WF-001` through `PG-WF-023` (plus parser guards `PG-WF-900`/`901`), SARIF emission, risk scoring, and optional adapters (`security/ci`) for GitLab CI, declarative Jenkinsfile, CircleCI, and Tekton.
- **Secrets Detection & Redaction (`security/secrets`)**: Gitleaks policy wrapper, raw token masking prior to telemetry egress, and streaming `LogEnvScanner` with ReDoS bounds, cross-chunk boundary scanning, and salted dedup fingerprints.
- **Artifact Integrity Verification (`security/artifacts`)**: Chunked SHA-256 constant-time verifier with tamper finding emission, optional Ed25519 / Sigstore Cosign signing verification, and SLSA v0.2 / v1.0 provenance checks.
- **FastAPI Backend & Database (`backend/app`)**: Argon2id + HS256 JWT / `HttpOnly` CSRF-enforced cookie auth, single-flight real GitHub repository scanning (`repo_scanner.py`) with in-memory `yaml.safe_load`, fingerprint deduplication and auto-resolution, `is_demo` isolation (`PIPELINEGUARD_DEMO_MODE=false` default), server-side `pipeline_id` + paginated list APIs (`X-Total-Count`), idempotent SQLite/PostgreSQL migrations (`python -m backend.app.migrate`), optional Slack webhook alerts, Prometheus `/metrics`, and `GET /api/settings/about`.
- **Gatehouse Web Platform (`dashboard/`)**: Interactive Landing Page + browser YAML playground (`/`), Operations Console (`/app/*`) with Evidence Drawer (real snippet separated from "Rule guidance"), Artifacts browser SHA-256 verifier, Pipeline connection & rescan workflows, and `Settings > About`.
- **Deployment & Release Tooling (`deploy/`, `scripts/`)**: Pinned `@sha256:` Dockerfiles, non-root `docker-compose.yml` (PostgreSQL + Prometheus + Grafana), `kubeconform`-validated Kubernetes manifests, `scripts/preflight.py`, `scripts/smoke_test.py`, and `docs/DEPLOY.md`.

### Security & Notes
- Intentionally vulnerable workflow fixtures under `security/workflow/labs/` and dummy secret samples under `security/secrets/test/samples/` exist solely for scanner verification.
- Optional advanced modules (`security/response`, RBAC/JIT/MFA `security/access`, `security/secrets/protection` KMS backends, `security/artifacts/integrity` registry adapters, `security/ci` runtime telemetry/vetting) remain OFF by default behind explicit configuration flags; see `docs/blueprint_status.md` for honest implementation vs. mock/library-only boundaries.
