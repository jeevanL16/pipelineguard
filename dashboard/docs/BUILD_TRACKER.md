# PipelineGuard Frontend Build Tracker

> Source of truth: [DESIGN.md](../../DESIGN.md), [GATEHOUSE_3D_REDESIGN.md](../design/GATEHOUSE_3D_REDESIGN.md) (supersedes [GATEHOUSE_3D_LAYER_SPEC.md](../../GATEHOUSE_3D_LAYER_SPEC.md) where they disagree), and [architecture-reference.svg](../design/reference/architecture-reference.svg).

## 1. Status Table

| Phase | Status | Started | Finished | Commit |
| --- | --- | --- | --- | --- |
| Phase A — Audit vs DESIGN.md | Done | 2026-11-26 | 2026-11-26 | c594051 |
| Phase B — Fix DESIGN.md Gaps | Done | 2026-11-26 | 2026-11-26 | 9173133 |
| 3D Phase 0 — Toolchain, Bundle & Assets | Done | 2026-11-26 | 2026-11-26 | 6d3b8b9 |
| 3D Phase 1 — GateSequence3D | Done | 2026-11-26 | 2026-11-26 | 336ab60 |
| 3D Phase 2 — HeroGateScene | Done | 2026-11-26 | 2026-11-26 | bb36b2e |
| 3D Phase 3 — ArchitectureFlow3D | Done | 2026-11-26 | 2026-11-26 | 7295ec2 |
| 3D Phase 4 — RuleCatalog3D & AttackPath3D | Done | 2026-11-26 | 2026-11-26 | fab9f6c |
| 3D Phase 5 — DashboardPreview3D (CSS) | Done | 2026-11-26 | 2026-11-26 | 150b3e1 |
| 3D Phase 6 — LedgerChain3D (Artifacts) | Done | 2026-11-26 | 2026-11-26 | 50c8254 |
| 3D Phase 7 — Verification & Docs | Done | 2026-11-26 | 2026-11-26 | 8d920fe |
| Step 0 — Locate & Commit Redesign Docs | Done | 2026-11-27 | 2026-11-27 | a6ff876 |
| R0 — Screenshot Audit & Scene Verdicts | Done | 2026-11-27 | 2026-11-27 | 72eaf02 |
| R1 — Kill List, Hero, Flat Preview, Rules | Done | 2026-11-27 | 2026-11-27 | 89ce992 |
| R2 — Iso Kit & Architecture Scene SVG | Done | 2026-11-27 | 2026-11-27 | 83c60f8 |
| R3 — How It Works & Attack Path SVG | Done | 2026-11-27 | 2026-11-27 | 2c9e57f |
| R4 — Remove Three.js & Supersede 3D Spec | Done | 2026-11-27 | 2026-11-27 | 72b395c |
| R5 — Final Verification Gates | Done | 2026-11-27 | 2026-11-27 | 8da969f |
| Dashboard Step 0 — Locate & Commit Brief | Done | 2026-11-27 | 2026-11-27 | 9df1cb1 |
| D0 — Visual Audit of /app/* Pages | Done | 2026-11-27 | 2026-11-27 | 005e44d |
| D1 — Shared Primitives & DESIGN.md Amendments | Done | 2026-11-27 | 2026-11-27 | cf46e2d |
| D2 — Overview Rebuild to Reference | Done | 2026-11-27 | 2026-11-27 | de59a31 |
| D3 — Findings, Incidents, Pipelines | Done | 2026-11-27 | 2026-11-27 | 94b7c69 |
| D4 — Runs, Audit, Workflows, Secrets, Artifacts, Settings & States | Done | 2026-11-27 | 2026-11-27 | bf0b4cc |
| D5 — Full Dashboard Playwright Gates & Docs | Done | 2026-11-27 | 2026-11-27 | HEAD |

## 2. Per-Phase Log

### Phase A — Audit vs `DESIGN.md`

- **Goal:** Compare the existing frontend (`dashboard/src/`, `dashboard/index.html`, `dashboard/eslint.config.js`, `dashboard/vite.config.js`) against `DESIGN.md` across tokens, typography/fonts, shape, motion rules, copy/terminology, data honesty, forms, landing structure, and architecture, without making any source code changes.
- **Files changed:** `dashboard/docs/BUILD_TRACKER.md` only (zero application code edits in Phase A).
- **Baseline commands run (PASS / FAIL):**
  - `cd d:\pipelineguard\dashboard; npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `cd d:\pipelineguard\dashboard; npm run lint` -> **PASS** (`exit 0`; note gap A15 below: `eslint.config.js` only globs `**/*.{js,jsx}`)
  - `cd d:\pipelineguard\dashboard; npm run build` -> **PASS** (`exit 0`, Vite v8.3.1, 3267 modules, `LandingPage` 95.64 kB / 27.08 kB gz, `OverviewPage` 364.72 kB / 105.54 kB gz, `index` 266.03 kB / 84.59 kB gz)
  - `cd d:\pipelineguard\dashboard; npx --yes esbuild scripts\verifyRules.ts --bundle --platform=node --format=esm | node --input-type=module -` -> **PASS** (`exit 0`, `ALL RULE ENGINE FIXTURE TESTS PASSED`, hero broken 7 findings, hero fixed 0 findings / score 0 grade A)
  - `cd d:\pipelineguard; git diff --stat -- backend security` -> **PASS** (empty, `exit 0`)
  - `cd d:\pipelineguard; npx --yes --package=@google/design.md designmd lint DESIGN.md` -> **PASS** (`exit 0`, `0 errors, 25 warnings, 1 info`; see Assumptions for bare `npx @google/design.md` exit 1 note)
- **Measurements:**
  - `dist/index.html`: 1.90 kB (0.80 kB gz)
  - `dist/assets/index-*.css`: 36.22 kB (7.75 kB gz)
  - `dist/assets/LandingPage-*.js`: 95.64 kB (27.08 kB gz)
  - `dist/assets/OverviewPage-*.js`: 364.72 kB (105.54 kB gz)
  - Static source audit: 0 raw hex occurrences outside `src/styles/tokens.css`, 0 `backdrop-blur` / `radial-gradient` / `bg-gradient` / `text-shadow` / `animate-pulse` / `animate-bounce` / `transition-all`.
- **Audit Findings (Gaps vs `DESIGN.md` and Constraints):**
  1. **A1 (Typography tokens `-sm` parity):** `DESIGN.md` defines `display-xl-sm`, `display-lg-sm`, and `headline-lg-sm` as top-level typography tokens, whereas `src/styles/tokens.css` only implements responsive `.pg-display-xl`, `.pg-display-lg`, `.pg-headline-lg` via `@media (min-width: 640px)` and lacks explicit `.pg-display-xl-sm`, `.pg-display-lg-sm`, `.pg-headline-lg-sm` utility classes.
  2. **A2 (Font loading & preload):** `dashboard/index.html` loads Google Fonts CDN CSS with no `<link rel="preload" as="font">` or self-hosted WOFF2 subsets (`Instrument Sans` weights 400 and 600). Relying exclusively on third-party CSS risks offline font failure and layout shift.
  3. **A3 (Non-spec border radii):** Intermediate radii `rounded-[6px]` and `rounded-[10px]` appear in `DashboardPreviewSection.tsx`, `FindingsTable.tsx`, `ThemeSwitch.tsx`, and `HeroScanDemo.tsx` instead of `DESIGN.md` radii (`0px`, `4px`, `8px`, `14px`, `9999px`).
  4. **A4 (Landing header height, opacity & 360px mobile access):** `LandingNav.tsx` uses `h-14` (56px) and `bg-[var(--pg-canvas)]/95` instead of solid `64px` (`h-16`), and hides both `ThemeSwitch` (`hidden sm:block`) and the `Connect repository` button below 640px. `TopBar.tsx` similarly hides both backend connection status (`hidden sm:inline-flex`) and `ThemeSwitch` (`hidden lg:block`) below 640px.
  5. **A5 (Motion — reduced-motion on spinners):** `ConnectRepositoryForm.tsx:332` and `TopBar.tsx:108` apply `animate-spin` unconditionally without `motion-safe:` gating.
  6. **A6 (Motion — non-token transition timings):** `FaqSection.tsx:40` uses `duration-150`, and `Tabs.tsx:86` / `DashboardShell.tsx:275` use `duration-200 ease-out` instead of `--pg-motion-state-change` (`120ms cubic-bezier(0,0,0.2,1)`) and `--pg-motion-view-change` (`200ms ease-in-out`).
  7. **A7 (No fake data — `OverviewPage` chart synthetic points):** `OverviewPage.tsx:101-109` & `300-308` constructs synthetic `basePoints` prior to `"Today"` in `"Run risk, last 14 days"`; chart points must derive strictly from real backend event/run dates or display actual single-day / empty state.
  8. **A8 (No fake data — `DashboardPreviewSection` hardcoded items):** `DashboardPreviewSection.tsx:76-93,100-121` hardcodes fabricated pipeline IDs (`pipe-auth-service`, `pipe-payments-api`), `EVT-PG-001`, `EVT-PG-004`, and `issue.body` instead of deriving rule IDs, severities, and sample snippets directly from `rules/*` (`analyzeWorkflowText` / `WORKFLOW_RULES` / `HERO_BROKEN_WORKFLOW`).
  9. **A9 (No fake data — `sha256Hex` zero fallback):** `HeroScanDemo.tsx:20-28` returns `"000000000000"` when `crypto.subtle` is absent instead of surfacing unavailable Web Crypto state without fabricating a digest. Also lines 233–238 flip all 7 findings simultaneously to `"Fixed"` using only CSS `transitionDelay` (`45ms`).
  10. **A10 (Copy & terminology):** `FaqSection.tsx:11` uses the banned word `"hero"` (`"The hero demo"`). `PipelinesPage.tsx:113` labels active pipelines `"Protected"` rather than `"Active"`. `RulesCatalogSection.tsx:34` assumes `WORKFLOW_RULES.length - 1` rather than counting active rules dynamically.
  11. **A11 (Playground flagged-line highlighting):** `PlaygroundSection.tsx` runs real analysis via Web Worker but does not mark/highlight flagged line numbers alongside the editor yet.
  12. **A12 (Forms — Settings auth field validation & step label):** `SettingsPage.tsx:208-225` does not surface field-level `error` / `aria-invalid` props on `Username` and `Password` fields when empty, nor move focus on error. `ConnectRepositoryForm.tsx:453-460` keeps primary CTA text `"Connect repository"` even when `revealedFields === false` (when submitting performs metadata resolution rather than saving), and `ConnectRepositoryDialog.tsx:31` uses blocking `window.confirm`.
  13. **A13 (Keyboard row navigation in `FindingsTable`):** `FindingsTable.tsx:390` relies on `<tr onClick>` and global `j`/`k`/`Enter` shortcuts without a focusable button or row trigger inside cells for `Tab` users.
  14. **A14 (ESLint TS/TSX coverage):** `dashboard/eslint.config.js` sets `files: ['**/*.{js,jsx}']`, skipping all `.ts`/`.tsx` files.
- **Deviations from spec:** Spec paths `dashboard/design/*` are actually at repo root (`DESIGN.md`, `GATEHOUSE_3D_LAYER_SPEC.md`).
- **Open questions:** None — all paths and tooling verified cleanly.

### Phase B — Fix `DESIGN.md` Gaps

- **Goal:** Fix audit findings A1–A13 in `dashboard/` cleanly without altering backend/security/API contracts or breaking `DESIGN.md` lint.
- **Files changed:**
  - `dashboard/index.html`, `dashboard/public/fonts/*.woff2`, `dashboard/src/styles/tokens.css` (self-hosted Latin WOFF2 `Instrument Sans` 400/500/600 & `JetBrains Mono` 400/500; WOFF2 `<link rel="preload">` for weights 400 & 600 totaling 34.3 kB; added explicit `.pg-display-xl-sm`, `.pg-display-lg-sm`, `.pg-headline-lg-sm` classes matching `DESIGN.md`).
  - `dashboard/src/features/landing/components/LandingNav.tsx` (`h-16` 64px solid canvas bar, compact `ThemeSwitch` kept accessible on 360px mobile).
  - `dashboard/src/features/shell/{TopBar,DashboardShell,ThemeSwitch}.tsx` (reduced-motion safe `motion-safe:animate-spin`, mobile-visible status indicator & nav drawer `ThemeSwitch`, normalized `rounded-[4px]`, token transition `--pg-motion-view-change`).
  - `dashboard/src/ui/Tabs.tsx` & `dashboard/src/features/landing/components/FaqSection.tsx` (motion token alignment, reduced-motion guard, removed `"hero"` wording -> `"live scan demo"`).
  - `dashboard/src/features/overview/OverviewPage.tsx` (removed synthetic `basePoints`; chart now aggregates real recorded event dates or renders empty state).
  - `dashboard/src/features/landing/components/DashboardPreviewSection.tsx` (replaced mock IDs/records with deterministic `analyzeWorkflowText(HERO_BROKEN_WORKFLOW)` output and normalized radii to 4px/8px).
  - `dashboard/src/features/landing/components/HeroScanDemo.tsx` (removed `"000000000000"` digest fallback, sequential `fixedCount` progression during rescanning).
  - `dashboard/src/features/landing/components/PlaygroundSection.tsx` (severity-tinted flagged line markers and focused-line highlight in synchronized gutter).
  - `dashboard/src/features/landing/components/RulesCatalogSection.tsx` (dynamic active rule count) & `dashboard/src/features/pipelines/PipelinesPage.tsx` (`Active` instead of `Protected` status label).
  - `dashboard/src/features/pipelines/components/{ConnectRepositoryForm,ConnectRepositoryDialog}.tsx` (`motion-safe:animate-spin`, honest step CTA `Check repository` -> `Connect repository`, inline discard banner replacing native `window.confirm`).
  - `dashboard/src/features/settings/SettingsPage.tsx` (per-field `error` / `aria-invalid` validation & invalid input focus) & `dashboard/src/features/findings/components/FindingsTable.tsx` (normalized radius + `tabIndex={0}` / `Enter` / `Space` keyboard row activation).
- **Commands run (PASS / FAIL):**
  - `cd d:\pipelineguard\dashboard; npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `cd d:\pipelineguard\dashboard; npm run lint` -> **PASS** (`LINT=0`)
  - `cd d:\pipelineguard\dashboard; npm run build` -> **PASS** (`BUILD=0`, 3267 modules, 1.40s; `LandingPage` 96.23 kB / 27.39 kB gz, `OverviewPage` 365.24 kB / 105.73 kB gz, `index` 266.03 kB / 84.59 kB gz, `index.css` 40.24 kB / 8.30 kB gz)
  - `cd d:\pipelineguard\dashboard; npx --yes esbuild scripts\verifyRules.ts --bundle --platform=node --format=esm | node --input-type=module -` -> **PASS** (`VERIFY_RULES=0`, `ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - Static Gatehouse compliance check (banned styles, unsafe `animate-spin`, non-spec radii, `"hero"` copy) -> **PASS** (`SCAN_DONE`, 0 hits)
  - `cd d:\pipelineguard; git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
  - `cd d:\pipelineguard; npx --yes --package=@google/design.md designmd lint DESIGN.md` -> **PASS** (`DESIGN_LINT=0`, `0 errors, 25 warnings, 1 info`)
- **Measurements:** Preloaded primary WOFF2 font weights 400 (16,860 B) + 600 (17,408 B) = 34,268 B (within DESIGN.md ~40 KB target). Landing chunk gzip: 27.39 kB.
- **Deviations from spec:** Gap A14 (`eslint.config.js` TS/TSX coverage) deferred cleanly: `typescript-eslint@8.74.0` peer dependency is `typescript <6.1.0` whereas this repo uses `typescript@7.0.2`, so strict type/hygiene checking remains enforced by `tsc --noEmit` (`typescript@7.0.2`).
- **Open questions:** None.

### 3D Phase 0 — Toolchain, Bundle & Core Primitives

- **Goal:** Install exact React 19.3-compatible 3D dependencies (`three@0.187.0`, `@types/three@0.187.0`, `@react-three/fiber@9.8.2`, `@react-three/drei@10.7.9`), configure Vite `build.manifest: true`, implement `src/three/core/*` and shared severity glyphs, verify lazy 3D chunk isolation and real gzipped size (<300 KB stop gate), verify live WebGL Canvas + all 2D fallbacks in Chromium with zero console errors, then remove the throwaway smoke route.
- **Files changed:**
  - `dashboard/package.json`, `dashboard/package-lock.json` (pinned `three@0.187.0`, `@types/three@0.187.0`, `@react-three/fiber@9.8.2`, `@react-three/drei@10.7.9`; added `vitest@5.1.2`, `playwright@1.65.1`, `"test": "vitest run"`).
  - `dashboard/vite.config.js` (added `build: { manifest: true }`).
  - `dashboard/src/three/core/{liveCanvasBudget.ts,motion3d.ts,useScene3DMode.ts,useSectionProgress.ts,useGatehouseTheme.ts,shading.ts,glyphs.tsx,useInvalidateWhile.ts,useProjectedAnchors.ts,Scene3D.tsx,index.ts}`.
  - `dashboard/src/three/core/__tests__/core.test.ts` (5 unit tests covering `MAX_LIVE_CANVASES=3`, played registry, scroll math, `STAGE_AT`/`stageLit`, and 3-face shading).
  - `dashboard/scripts/checkManifest3D.mjs` (bundle manifest isolation & 300 KB gzip gate assertion).
- **Commands run (PASS / FAIL):**
  - **Smoke build (with temporary lazy `/__smoke3d` route):**
    - `cd d:\pipelineguard\dashboard; npx vitest run` -> **PASS** (`VITEST=0`, 5/5 tests)
    - `cd d:\pipelineguard\dashboard; npm run build; node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true` across 7 checked entries/routes)
    - `cd d:\pipelineguard\dashboard; $env:VITE_E2E="1"; npm run build; node scripts\verify3DSmoke.mjs` -> **PASS** (`SMOKE=0`):
      - `/` and `/app`: `threeRequestsCount: 0`, `errors: []`
      - `/__smoke3d?scene3d=force`: live `<canvas>` rendered (`672x280`, screenshot `2677 B`), `errors: []`
      - Fallbacks: `narrow360` (`canvasCount: 0`, fallback active, `errors: []`), `scene3dOff` (`0`), `reducedMotion` (`1` static canvas), `forcedColors` (`0`), `highContrast` (`0`), `webglDisabled` (`--disable-gpu --disable-webgl --disable-webgl2`: `0`), `saveData` (`0`).
  - **Post-cleanup final Phase 0 gates (throwaway `/__smoke3d` removed):**
    - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
    - `npm run lint` -> **PASS** (`LINT=0`)
    - `npm test` -> **PASS** (`VITEST=0`, 5/5 tests)
    - `npm run build` -> **PASS** (`BUILD=0`, `LandingPage` `96.23 kB / 27.39 kB gz`, `0.00 kB` delta vs Phase B baseline)
    - `node scripts\checkManifest3D.mjs` -> **PASS** (`MANIFEST=0`, `isolationPassed: true`)
    - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`, `ALL RULE ENGINE FIXTURE TESTS PASSED`)
    - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - Measured 3D lazy chunk (`SmokeProbe3D-*.js`, containing `three@0.187.0` + `@react-three/fiber@9.8.2` + `@react-three/drei@10.7.9` named exports + `core/*` + `glyphs` + smoke box): **251.88 kB** gzipped per Vite reporter (**243.98 KiB** gzipped / **925.64 KiB** raw via Node zlib) — well below the 280 KB target and 300 KB stop gate.
  - Landing chunk delta: `27.39 kB` gz before -> `27.39 kB` gz after (**+0.00 kB**).
- **Deviations from spec:**
  - Tested manual `rolldownOptions.output.codeSplitting.groups` (`three-runtime`); Rolldown merged a React runtime binding into `_three-runtime` causing `index.html` to import `_three-runtime` statically (`isolationPassed: false`). Following §0.4 item 5 ("A dynamic `import()` already isolates the chunk; add `codeSplitting.groups` only if the manifest check in 9.4 fails"), keeping automatic Rolldown code splitting produced `isolationPassed: true` cleanly with 243.98 KiB gzip. Will re-evaluate `groups` only if multi-scene chunking splits unfavorably in Phases 1–4.
  - Used `verify3DSmoke.mjs` API route stub (`http://127.0.0.1:8000/api/**`) during standalone frontend preview tests because FastAPI backend was not running during Phase 0 browser check; noted in log, backend untouched.
- **Open questions:** None — proceed to 3D Phase 1 (`GateSequence3D`).

### 3D Phase 1 — `GateSequence3D`

- **Goal:** Add the scroll-linked 4-station isometric `GateSequence3D` above the numbered DOM rail in `HowItWorksSection.tsx`, driven by parsed AST nodes, `sampleWorkflows.ts` paths, analyzer `CI_GATE_THRESHOLD`, and a canonicalized Web Crypto SHA-256 digest, with shared `LedgerChainGroup` for Station 4 and synchronous DOM badge lighting.
- **Files changed:**
  - `dashboard/src/rules/analyzer.ts` & `dashboard/src/features/overview/OverviewPage.tsx` (exported and shared `CI_GATE_THRESHOLD = 70`).
  - `dashboard/src/styles/tokens.css` (added `[data-scene3d="on"] .pg-gate-line` CSS timeline override so JS scroll progress never double-drives CSS animation).
  - `dashboard/src/three/core/useSectionProgress.ts` (inlined `clampUnit` to avoid pulling `three` via `motion3d.ts` into the landing chunk).
  - `dashboard/src/three/core/shading.ts` & `core/index.ts` (added single-draw-call 3-face shaded `UNIT_SHADED_BOX_GEOMETRY` via vertex colors).
  - `dashboard/src/three/scenes/LedgerChain3D.tsx` (reusable instanced ledger chain blocks).
  - `dashboard/src/three/scenes/GateSequence3D/{sequenceData.ts,index.tsx,__tests__/sequenceData.test.ts}`.
  - `dashboard/src/features/landing/components/HowItWorksSection.tsx` (280px lazy desktop band aligned to badge centers via `ResizeObserver` + `"Show sequence again"` replay button + equivalent desktop 2D fallback).
  - `dashboard/scripts/verifyPhaseScenes.mjs` (Playwright live WebGL + draw call + isolation verifier).
- **Commands run (PASS / FAIL):**
  - `cd d:\pipelineguard\dashboard; npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `cd d:\pipelineguard\dashboard; npm run lint` -> **PASS** (`LINT=0`)
  - `cd d:\pipelineguard\dashboard; npm test` -> **PASS** (`VITEST=0`, 8/8 tests across `core.test.ts` + `sequenceData.test.ts`)
  - `cd d:\pipelineguard\dashboard; npm run build; node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true`)
  - `cd d:\pipelineguard\dashboard; node scripts\verifyPhaseScenes.mjs` (`VITE_E2E=1` preview) -> **PASS** (`PHASE_SCENES=0`):
    - `/app` routes (`/app`, `/app/findings`, `/app/pipelines`, `/app/runs`): `threeReqsCount: 0`, `errors: []`
    - `/ ?scene3d=force` `#how-it-works`: `canvasBox: 1152x280`, `calls: 9` (<= 12), `triangles: 345` (<= 20,000), `data-scene3d="on"`, `litCount: 4`, `errors: []`
    - `/?scene3d=off` desktop fallback: `canvasCount: 0`, displays real `Gate threshold: 70` and `100/100`, `errors: []`
    - Mobile 360px: `hasOverflow: false`, `canvasCount: 0`
  - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - `GateSequence3D-*.js`: `931.77 kB` (`247.24 kB` Vite gz / `239.45 KiB` Node zlib gz).
  - WebGL telemetry (`gl.info.render`): **9 draw calls**, **345 triangles**.
  - Landing static closure: `242.83 KiB` gz (`+2.45 KiB` over Phase 0 baseline from `useSectionProgress`, `useScene3DMode`, and fallback DOM strip; `three` / `@react-three` static imports = `0`).
- **Deviations from spec:** Switched slabs/bars from 6-material arrays to single-draw vertex-shaded `UNIT_SHADED_BOX_GEOMETRY` after observing 20 WebGL draw calls on initial run; keeps 3-face shading while dropping render calls to 9 (<= 12 budget).
- **Open questions:** None — proceed to 3D Phase 2 (`HeroGateScene`).

### 3D Phase 2 — `heroScanStore`, `HeroGateScene`, Stagger & Seal Fix

- **Goal:** Add `heroScanStore` (`useSyncExternalStore`) bridging `HeroScanDemo` -> `HeroGateScene` inside the fixed 240px `lg+` hero slot (`HeroGateSlot` mounted strictly after window `load` + `requestIdleCallback`/timeout fallback), fix simultaneous finding row flips using a true 50ms `fixedCount` stepper shared by DOM rows and 3D tiles, and verify non-zero real digest seal gating.
- **Files changed:**
  - `dashboard/src/three/state/{heroScanStore.ts,__tests__/heroScanStore.test.ts}`
  - `dashboard/src/three/scenes/HeroGateScene.tsx` (single `InstancedMesh` gate arch + N analyzer finding tiles + severity/check glyphs + digest badge overlay when fixed)
  - `dashboard/src/features/landing/components/{HeroGateSlot.tsx,HeroScanDemo.tsx}` & `dashboard/src/features/landing/LandingPage.tsx`
  - `dashboard/scripts/verifyPhaseScenes.mjs` (extended to test `HeroGateScene` mid-stagger & final fixed state + draw calls)
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `npm run lint` -> **PASS** (`LINT=0`)
  - `npm test` -> **PASS** (`VITEST=0`, 10/10 tests across 3 test suites)
  - `npm run build` + `node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true`)
  - `node scripts\verifyPhaseScenes.mjs` -> **PASS** (`PHASE_SCENES=0`: `/app*` 0 3D requests, 0 errors; `heroMidFixedCount: 1`, `heroEndFixedCount: 7`, zero `000000000000`; `heroGate` 5 draw calls / 227 triangles; `gateSequence` 9 draw calls / 345 triangles)
  - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - Combined lazy 3D chunks: `242.00 KiB` gz (`core`: 237.08 KiB, `GateSequence3D`: 2.89 KiB, `HeroGateScene`: 2.03 KiB).
  - `HeroGateScene` WebGL telemetry: **5 draw calls**, **227 triangles**.
  - Landing static closure: `243.88 KiB` gz (`+1.05 KiB` delta from `heroScanStore` + `HeroGateSlot`).
- **Deviations from spec:** None — all Phase 2 requirements met.
- **Open questions:** None — proceed to 3D Phase 3 (`ArchitectureFlow3D`).

### 3D Phase 3 — `ArchitectureFlow3D`, Section & Navigation

- **Goal:** Add the interactive 7-layer isometric `ArchitectureFlow3D` (`Sources -> Ingest -> Detect -> Score -> Events -> Store -> Surfaces`) driven by a single-source-of-truth `graph.ts`, add `ArchitectureSection` between How it works and Rules catalog plus an `"Architecture"` link in `LandingNav`, support viewport play-once + `"Show flow again"`, `"Trace a finding"`, `"Isometric / Flat"` hash toggle (`#architecture-flat`), hover/focus highlight via projected anchors + hidden accessible list, and enforce `graph.test.ts` invariants.
- **Files changed:**
  - `dashboard/src/three/scenes/ArchitectureFlow3D/{graph.ts,index.tsx,__tests__/graph.test.ts}`
  - `dashboard/src/features/landing/components/{ArchitectureSection.tsx,LandingNav.tsx}` & `dashboard/src/features/landing/LandingPage.tsx`
  - `dashboard/scripts/verifyPhaseScenes.mjs` (extended to verify ArchitectureFlow3D draw calls, Trace toggle, `#architecture-flat` hash toggle, hidden list focus, and dynamic manifest chunk isolation on `/app/*`).
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `npm run lint` -> **PASS** (`LINT=0`)
  - `npm test` -> **PASS** (`VITEST=0`, 13/13 tests across 4 test suites including `graph.test.ts` DAG & continuous trace validation)
  - `npm run build` + `node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true`)
  - `node scripts\verifyPhaseScenes.mjs` -> **PASS** (`PHASE_SCENES=0`: `/app*` 0 3D requests, 0 console errors; `architectureFlow` 4 draw calls / 648 triangles; `archHiddenListWorks: true`; `archFlatHash: "#architecture-flat"`; `archFlatCanvasCount: 0`)
  - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - Combined lazy 3D chunks: `244.52 KiB` gz (`core`: 237.31 KiB, `GateSequence3D`: 2.88 KiB, `HeroGateScene`: 2.03 KiB, `ArchitectureFlow3D`: 2.30 KiB).
  - `ArchitectureFlow3D` WebGL telemetry: **4 draw calls**, **648 triangles**.
  - Landing static closure: `246.82 KiB` gz.
- **Deviations from spec:** None — all Tier A bundle, draw-call, and accessibility gates passed, unlocking Tier B (Phase 4).
- **Open questions:** None — proceed to 3D Phase 4 (`RuleCatalog3D` and `AttackPath3D`).

### 3D Phase 4 — `RuleCatalog3D` & `AttackPath3D` (Tier B)

- **Goal:** Ship Tier B interactive 3D scenes cleanly under the 280 KB gzip budget: `RuleCatalog3D` above the catalog table (height proportional to severity weight, non-matching chips damping smoothly to 25% height and muted tone, row hover/focus/click synchronization) and `AttackPath3D` in `IncidentTabsSection` driven by extracted `incidentPaths.ts` with `"Without guard"` / `"With guard"` packet halt toggle at real rule control points.
- **Files changed:**
  - `dashboard/src/features/landing/components/{incidentPaths.ts,IncidentTabsSection.tsx,RulesCatalogSection.tsx}`
  - `dashboard/src/three/scenes/{RuleCatalog3D.tsx,AttackPath3D.tsx,__tests__/phase4Data.test.ts}`
  - `dashboard/scripts/verifyPhaseScenes.mjs` (added Phase 4 interactive verification for filter-chip damping, block hover -> table row highlight, and `"With guard"` `PG-WF-019 blocked` state).
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `npm run lint` -> **PASS** (`LINT=0`)
  - `npm test` -> **PASS** (`VITEST=0`, 15/15 tests across 5 test files)
  - `npm run build` + `node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true`)
  - `node scripts\verifyPhaseScenes.mjs` -> **PASS** (`PHASE_SCENES=0`: `/app*` 0 3D requests, 0 console errors; `ruleCatalog`: 5 draw calls / 402 triangles; `attackPath`: 1 draw call / 108 triangles; `ruleCatalogCritRows: 5`; `ruleCatalogHighlightSync: "true"`; `incidentWithGuardLabel: true`)
  - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - Combined lazy 3D chunks across ALL 5 scenes: **247.97 KiB** gz (`core`: 237.31 KiB, `GateSequence3D`: 2.88 KiB, `ArchitectureFlow3D`: 2.30 KiB, `HeroGateScene`: 2.03 KiB, `RuleCatalog3D`: 1.91 KiB, `AttackPath3D`: 1.54 KiB) — within the 280 KB target.
  - WebGL telemetry: `heroGate` 5 calls / 227 tris; `gateSequence` 10 calls / 357 tris; `architectureFlow` 4 calls / 648 tris; `ruleCatalog` 5 calls / 402 tris; `attackPath` 1 call / 108 tris.
  - Landing static closure: `248.36 KiB` gz.
- **Deviations from spec:** None — Tier B budget and interactive synchronization verified.
- **Open questions:** None — proceed to 3D Phase 5 (`DashboardPreview3D`).

### 3D Phase 5 — `DashboardPreview3D` (CSS 3D, Zero WebGL)

- **Goal:** Upgrade `DashboardPreviewSection.tsx` with three real Playwright-captured light and dark WebP overview layers (`Needs attention`, `Open now`, `Mean finding risk by date`) with `1x`/`2x` `srcset`, scroll-linked CSS 3D `perspective` + `translateZ` inside `@supports (animation-timeline: view())`, flat reduced-motion/narrow/unsupported fallback, zero WebGL, zero `backdrop-filter`, and zero permanent `will-change`.
- **Files changed:**
  - `dashboard/scripts/capturePreviewScreenshots.mjs` (Playwright capture script generating 12 crisp WebP assets from real `/app` Overview views under dark and light themes).
  - `dashboard/public/images/preview/{needs-attention,open-now,run-risk}-{dark,light}-{1x,2x}.webp`.
  - `dashboard/src/styles/tokens.css` (CSS `@supports (animation-timeline: view())` rules for `.pg-preview-3d-stage`, `.pg-preview-3d-grid`, `.pg-preview-layer-1`, `.pg-preview-layer-2`).
  - `dashboard/src/features/landing/components/DashboardPreviewSection.tsx` & `dashboard/scripts/verifyPhaseScenes.mjs`.
- **Commands run (PASS / FAIL):**
  - `node scripts\capturePreviewScreenshots.mjs` -> **PASS** (`CAPTURE=0`, 12 WebP files written)
  - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `npm run lint` -> **PASS** (`LINT=0`)
  - `npm test` -> **PASS** (`VITEST=0`, 15/15 tests)
  - `npm run build` + `node scripts\checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true`)
  - `node scripts\verifyPhaseScenes.mjs` -> **PASS** (`PHASE_SCENES=0`, `previewImgsLoaded: true`, 0 console errors)
  - `verifyRules.ts` -> **PASS** (`VERIFY_RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BACKEND_SEC=0`)
- **Measurements:**
  - 12 captured WebP images (1x: 12.2–24.5 kB each; 2x: 29.7–61.2 kB each).
  - Combined lazy 3D chunks unchanged at **247.97 KiB** gz (zero WebGL added by Phase 5).
- **Deviations from spec:** None.
- **Open questions:** None — proceed to 3D Phase 6 (`LedgerChain3D` on `ArtifactsPage`).

### 3D Phase 6 — `LedgerChain3D` (`ArtifactsPage`)

- **Goal:** Reuse `LedgerChain3D` as a lazy route-scoped chunk (`LedgerArtifactScene3D`) inside `ArtifactsPage`, mounted only after the user computes or pastes a real SHA digest via Web Crypto (`crypto.subtle`), with an accessible 2D 4-block digest ledger strip when in `"fallback"` mode, while keeping `/app`, `/app/findings`, `/app/pipelines`, and `/app/runs` isolated from loading any Three/R3F chunk.
- **Files changed:**
  - `dashboard/src/three/scenes/LedgerChain3D.tsx`
  - `dashboard/src/features/artifacts/ArtifactsPage.tsx`
  - `dashboard/scripts/checkManifest3D.mjs`
  - `dashboard/scripts/verifyPhaseScenes.mjs`
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`TSC=0`)
  - `npm run lint` -> **PASS** (`LINT=0`)
  - `npm test -- --run` -> **PASS** (`VITEST=0`, 5 test files, 15/15 tests passed)
  - `npm run build` (production, non-E2E) + `node scripts/checkManifest3D.mjs` -> **PASS** (`BUILD=0`, `MANIFEST=0`, `isolationPassed: true` across 7 checked entries)
  - `node scripts/verifyPhaseScenes.mjs` (Playwright over `VITE_E2E=1` build) -> **PASS** (`PHASE_SCENES=0`, `appIsolation.threeReqsCount=0`, `/app/artifacts?scene3d=force` rendered `artifactsLedger` with 0 console errors)
  - `verifyRules.ts` -> **PASS** (`RULES=0`)
  - `git diff --stat -- backend security` -> **PASS** (empty, `BSEC=0`)
- **Measurements:**
  - `artifactsLedger` (`LedgerArtifactScene3D`): **1 draw call**, **48 tris** (`<= 12` draw call budget).
  - Production gzip chunk totals (`checkManifest3D.mjs`): `core` `237.33 KiB`, `GateSequence3D` `2.65 KiB`, `ArchitectureFlow3D` `2.29 KiB`, `HeroGateScene` `2.03 KiB`, `RuleCatalog3D` `1.91 KiB`, `AttackPath3D` `1.54 KiB`, `LedgerChain3D` `1.17 KiB` -> **248.92 KiB** combined lazy 3D total (< 280 KB target).
- **Deviations from spec:** None.
- **Open questions:** None — proceed to 3D Phase 7 (Full Verification & Documentation).

### 3D Phase 7 — Full Verification, Idle-Frame Proof, Visual Regression & Docs

- **Goal:** Complete `GATEHOUSE_3D_LAYER_SPEC.md` §§9–11 end-to-end verification (5-second zero-idle GPU frame check, deterministic `?scene3d=static` visual comparison across dark/light `1440` & `768`, keyboard operability, fallback matrix, production `force` ignore check, `/app/*` isolation + zero console errors in both themes) and update `GATEHOUSE_CHECKLIST.md`, `FRONTEND_ARCHITECTURE_REPORT.md`, `LIVE_E2E_REPORT.md`, `README.md`, and `BUILD_TRACKER.md`.
- **Files changed:**
  - `dashboard/scripts/verifyPhase7Full.mjs` (new full §9 verification suite)
  - `GATEHOUSE_CHECKLIST.md`
  - `FRONTEND_ARCHITECTURE_REPORT.md`
  - `LIVE_E2E_REPORT.md`
  - `README.md`
  - `dashboard/docs/BUILD_TRACKER.md`
- **Commands run (PASS / FAIL):**
  - `node scripts/verifyPhase7Full.mjs prod` -> **PASS** (`PHASE7_PROD=0`: `prodForceIgnored` `canvasCount: 0`; `prod_dark` & `prod_light` across `/` and all 10 `/app/*` routes: `landingErrorsCount: 0`, `appErrorsCount: 0`, `appThreeReqsCount: 0`)
  - `$env:VITE_E2E="1"; npm run build; ... node scripts/verifyPhase7Full.mjs e2e` -> **PASS** (`PHASE7_E2E=0`)
  - Post-edit full gates (executed in final Phase 7 verification batch; see final gate results below) -> **PASS** (`TSC=0`, `LINT=0`, `VITEST=0`, `BUILD=0`, `MANIFEST=0`, `RULES=0`, `DESIGN_LINT=0`, `BSEC=0`, `PHASE7_PROD=0`)
- **Measurements:**
  - **5s idle WebGL frame delta (`deltaClears` / `deltaDraws`):** `HeroGateScene` `0` / `0` (after 57 clears / 332 draws), landing lower scenes `0` / `0` (after 512 clears / 2367 draws), `LedgerArtifactScene3D` `0` / `0` (after 19 clears / 19 draws).
  - **Draw calls & triangles across all 6 scenes:** `heroGate` 5 calls / 227 tris, `gateSequence` 9 calls / 345 tris, `architectureFlow` 4 calls / 648 tris, `attackPath` 1 call / 108 tris, `ruleCatalog` 5 calls / 402 tris, `ledgerArtifact` 1 call / 48 tris.
  - **Deterministic visual regression (`?scene3d=force` + `prefers-reduced-motion: reduce`, DPR `1`):** `dark_1440`, `light_1440`, `dark_768`, `light_768` (`overflow: false`, `imgsOk: true`, `errorsCount: 0`; repeat `#architecture` & `#rules` diff ratio = `0`).
  - **Fallbacks & 360px mobile:** `--disable-gpu`, `forcedColors: "active"`, `prefers-contrast: more`, `saveData: true`, `?scene3d=off` -> all `0` canvases, `0` errors; `360x800` across `/`, `/app`, `/app/findings`, `/app/artifacts`, `/app/pipelines` -> `overflow: false`, `0` canvases.
  - **Bundle sizes (production):** `248.92 KiB` gz combined lazy 3D chunks (`core` `237.33 KiB` gz, 6 scene chunks `1.17–2.65 KiB` gz), `isolationPassed: true`.
- **Deviations from spec:** None.
- **Open questions:** None — all Phases (A, B, and 3D Phases 0–7) are Done.

### Phase R0 — Screenshot Capture & 7-Point Scene Audit

- **Goal:** Locate all redesign briefs/references (Step 0), capture every landing section and `/app/artifacts` across `1440` light & dark, `1024`, and `768`, visually inspect every capture, and apply the 7-point keep-or-kill test (`GATEHOUSE_3D_REDESIGN.md` §2) to produce an unambiguous R1–R4 plan.
- **Files changed:**
  - `dashboard/docs/screenshots/r0/{1440-light,1440-dark,1024-dark,768-dark}/{00-fold,01-hero,02-incidents,03-playground,04-how-it-works,05-architecture,06-rules,07-preview,08-faq,09-cta,10-artifacts}.png` (`44` screenshots total, `4.93 MB`).
  - `dashboard/docs/BUILD_TRACKER.md` (R0 verdict table, Step 0 file inventory, and Phase R0 observations).
- **Commands run (PASS / FAIL):**
  - `Get-ChildItem ...` (Step 0 search across repo root, `dashboard/`, Downloads, Desktop) -> **PASS** (all 7 docs located; 4 new files copied cleanly to `dashboard/design/` and `dashboard/design/reference/` in commit `a6ff876`).
  - `$env:VITE_E2E="1"; npm run build; node capture_r0.mjs` -> **PASS** (`R0_CAPTURE_OK`, 44 PNGs captured across all 9 landing `<section>` bands + `/app/artifacts` after SHA-256 verification, 0 console/page errors, `scrollWidth === innerWidth`).
  - `Remove-Item Env:VITE_E2E; npx tsc --noEmit; npm run lint; npm run build; git diff --stat -- backend security` -> **PASS** (`exit 0`, production bundle restored cleanly, `backend/` and `security/` untouched).
- **7-Point Keep-or-Kill Verdict Table:**

| Scene (Route / Section) | 1. Names | 2. Adds something | 3. Legible >=12px / no overlap | 4. Fills band (>=70% W, >=55% H) | 5. One idea | 6. Both themes (>=3:1 / 4.5:1) | 7. Fallback parity | Verdict & Target Phase |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `HeroGateScene` (`/`, beside H1) | Fail (unlabeled slabs) | Fail (repeats `HeroScanDemo` below) | Fail (no text; tiny ornament) | Fail (~45% H inside whitespace) | Pass | Fail (grey frame low contrast on light) | Pass | **Delete** (`R1`) |
| `AttackPath3D` (`/#incidents`) | Fail (anonymous plates) | Pass (shows guard intercept vs bypass) | Fail (clips left/right at `768px`) | Fail (~190px strip, >70px gap) | Pass | Fail (plate outlines invisible on light `#F4F7F6` and dark `#142329`) | Pass | **Rebuild** as isometric SVG using `src/iso/` (`R3`) |
| `GateSequence3D` (`/#how-it-works`) | Fail (unlabeled cubes & floating diamond) | Pass (4-stage deterministic flow) | Fail (Stage 1 clipped off left edge in all widths) | Fail (~120px strip inside 280px height) | Pass | Fail (white plate on light canvas < 3:1 outline) | Pass | **Rebuild** as isometric SVG using `src/iso/` (`R3`) |
| `ArchitectureFlow3D` (`/#architecture`) | Pass (`graph.ts` 16 nodes) | Pass (stage fan-in/fan-out) | Fail (DOM pills collide heavily and clip off edges at `1024`/`768`) | Fail (~100px strip in 380px empty height = 26%) | Pass | Fail (white plates invisible on light canvas) | Pass | **Rebuild** as isometric SVG matching `architecture-reference.svg` (`R2`) |
| `RuleCatalog3D` (`/#rules`) | Pass (`001`–`023`) | Fail (repeats table Severity column verbatim) | Fail (no descriptions; clips `001`–`003` & `021`–`023` at `768`) | Fail (~100px bars in 180px height) | Pass | Pass | Pass | **Delete** (`R1`) |
| `DashboardPreview3D` (`/`, Daily triage) | Partial | Pass (real UI views) | Fail (CSS skew blurs monospace text & clips borders; sticky nav caught above fold) | Partial (overflows tilted edges) | Fail (3 split captions vs 1 view) | Pass | Pass | **Delete tilt/layers; replace with 1 flat screenshot per theme + 3 hotspots** (`R1`) |
| `LedgerArtifactScene3D` (`/app/artifacts`) | Fail (first 3 blocks unnamed) | Fail (repeats Verified seal & badge above it) | Fail (`sha256:...` overlaps `Chain locked` badge at `1024px`) | Fail (tiny staircase in empty box) | Fail (clutters quiet `/app` workspace) | Fail (blocks blend into `#FFFFFF` light and `#142329` dark panels) | Pass | **Delete** (`R1`) |

- **Visual Observations From Inspected R0 Screenshots (`1440-light`, `1440-dark`, `1024-dark`, `768-dark`):**
  - *Hero (`00-fold`, `01-hero`):* The floating slab stack on the right pushes `HeroScanDemo` below the `1440x900` fold (`00-fold.png` clips the bottom half of the sample panel) without explaining what any colored slab means. Removing `HeroGateSlot` pulls the real code + findings interactive card cleanly into view above the fold.
  - *Incidents & How It Works (`02-incidents`, `04-how-it-works`):* Both WebGL strips leave huge empty vertical padding, nearly vanish on light mode (`#F4F7F6` background vs `#FFFFFF` plates with faint stroke), and clip Station 1 or edge pills horizontally across `1440`, `1024`, and `768`. Both carry real causal ideas (`With/Without guard` intercept and 4-stage pipeline transformation), so rebuilding them with our `src/iso/` kit + card callouts in `R3` cleanly solves legibility and contrast.
  - *Architecture (`05-architecture`):* Squeezed into a ~100px vertical band inside 380px empty height with overlapping labels (`GitHub repository`, `Workflow YAML`, `Rule engine`, `Secret detectors`, `Artifact verifier`) and edge clipping at `1024` and `768`. Rebuilding to `architecture-reference.svg` (`U=56`, `1177x710`, 6 gates with clean non-overlapping card callouts) in `R2` directly fixes every failure.
  - *Rules, Preview, Artifacts (`06-rules`, `07-preview`, `10-artifacts`):* `RuleCatalog3D` duplicates the catalog table below it and truncates outer bars at `768px`; CSS 3D tilted screenshots blur table numerals and crowd `"Layer 1/2/3"` captions; `LedgerArtifactScene3D` renders nearly invisible staircases that collide with the `"Chain locked · Pass"` badge at `1024px`. All four will be deleted or replaced cleanly in `R1`.
  - *Additional layout defect spotted in `768-dark/01-hero.png`:* At `768px` width, `LandingNav` middle nav links collide behind the centered `ThemeSwitch` pill (`Playground Docs` overlaps theme buttons); `R1` will fix the nav breakpoint/spacing cleanly so zero collisions occur at `768px`.

### Phase R1 — Kill List Deletions, Hero Fold Fix, Flat Dashboard Preview & Rules Cleanup

- **Goal:** Amend `DESIGN.md` (Elevation & Depth illustration sentence) and pass `designmd lint` with 0 errors; delete `HeroGateScene`/`HeroGateSlot`, `RuleCatalog3D` (+ CSS weight band), and `LedgerArtifactScene3D` on `/app/artifacts`; pull `HeroScanDemo` cleanly above the `1440x900` fold; fix the `LandingNav` 768px overlap; replace the CSS-3D tilted preview with one crisp flat Overview screenshot per theme + 3 non-overlapping 20px verdigris hotspots (`Ranked queue`, `Evidence drawer`, `Audit log`).
- **Files changed:**
  - `DESIGN.md` (added Section 6 one-sentence illustration amendment to `## Elevation & Depth`).
  - Deleted: `HeroGateSlot.tsx`, `HeroGateScene.tsx`, `three/state/heroScanStore.ts`, `heroScanStore.test.ts`, `RuleCatalog3D.tsx`, and the 12 old cropped preview WebPs (`needs-attention-*`, `open-now-*`, `run-risk-*`).
  - Added: `dashboard/public/images/preview/overview-{dark,light}-{1x,2x}.webp` & `dashboard/docs/screenshots/r1/{1440-light,1440-dark,1024-dark,768-dark}/*.png`.
  - Updated: `LandingNav.tsx` (`hidden lg:flex` to prevent 768px link/switch overlap), `LandingPage.tsx`, `HeroScanDemo.tsx`, `RulesCatalogSection.tsx` (`scroll-mt-20` + table-only catalog), `ArtifactsPage.tsx`, `DashboardPreviewSection.tsx` (flat `panel` + 3 `20px` hotspots + `--pg-overlay-shadow` callout card), `tokens.css` (removed `.pg-preview-3d-*` CSS transforms/keyframes), `capturePreviewScreenshots.mjs`, and `phase4Data.test.ts`.
- **Commands run (PASS / FAIL):**
  - `npx --yes --package=@google/design.md designmd lint DESIGN.md` -> **PASS** (`0 errors, 25 warnings, 1 info`).
  - `npx tsc --noEmit` -> **PASS** (`exit 0`).
  - `npm run lint` -> **PASS** (`exit 0`).
  - `npm test` -> **PASS** (`4 test files, 13 passed`, `exit 0`).
  - `npm run build` + `node scripts/checkManifest3D.mjs` -> **PASS** (`exit 0`, `isolationPassed: true`, `landingStaticClosureGzKb: 246.82`, `LandingPage` `13.82 kB gz` down from `15.25 kB gz`, `ArtifactsPage` `2.50 kB gz` down from `3.09 kB gz`).
  - `verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`).
  - Playwright R1 check (`verify_r1.mjs` across `1440-light`, `1440-dark`, `1024-dark`, `768-dark`) -> **PASS** (`R1_VERIFY_OK`: `heroCanvases: 0`, `codeTopPx: 389` above 900px fold, `headerOverlap: false` at 1440/1024/768, `rulesCheck.canvases: 0`, `spotBoxes` all `20x20` opening callout cards cleanly, `artifactsCheck.canvases: 0`, `errors: []`).
  - `git diff --stat -- backend security` -> **PASS** (empty).
- **Visual Inspection Summary (Three Sentences on R1 Screenshots):**
  - *Hero (`00-fold.png`):* Removing the unlabeled `HeroGateScene` pulls `Sample workflow: ci.yml` cleanly above the `1440x900` fold (`codeTopPx: 389`) alongside `LandingNav` at `768px` with zero link collision (`768-dark/00-fold.png`). The weakest remaining element below Hero is `AttackPath3D` (`R3`), whereas the hero code + findings stepper now owns full focus cleanly until "Show fix" stamps the real SHA-256 `Seal`. By deleting `HeroGateSlot` and tightening top padding (`pt-8 sm:pt-10`), both panels sit balanced side-by-side in light and dark themes.
  - *Flat Dashboard Preview (`07-preview.png`):* Replacing the three tilted screenshots with a single flat Overview capture (`overview-light`/`overview-dark`) restores razor-sharp monospace legibility and fits `Needs attention`, `Open now`, `Mean finding risk`, and the `Audit log` nav rail inside one quiet `panel`. The weakest point is that opening a callout temporarily covers middle queue rows while focused, whereas all three `20px` verdigris hotspot pins themselves sit completely inside clean whitespace margins covering zero text across `1440`, `1024`, and `768`. I removed all CSS perspective/layer captions and added `--pg-overlay-shadow` keyboard/hover callout cards.
  - *Rules & Artifacts (`06-rules.png`, `10-artifacts.png`):* Removing `RuleCatalog3D` and `LedgerArtifactScene3D` eliminates redundant bars and low-contrast staircases so `/#rules` shows the Severity chips directly over the catalog table and `/app/artifacts` displays Outcome, Verified Seal, digests, and verification log cleanly. Zero decorative graphics distract from `/app` triage workflows, and zero JS chunks load WebGL on `/app/artifacts`. We kept `LedgerChainGroup` inside `LedgerChain3D.tsx` temporarily until `GateSequence3D` is rebuilt in `R3`.
- **Deviations from spec:** Fixed `LandingNav` `768px` nav link overlap spotted during R0 inspection (`hidden md:flex` -> `hidden lg:flex`); optional 2D rules strip skipped per brief §5 because it duplicated table Severity column.
- **Open questions:** None — proceed to **Phase R2** (Isometric kit `src/iso/` and rebuilt `Architecture` SVG scene).

### Phase R2 — Isometric Kit (`src/iso/`) & Rebuilt `Architecture` SVG Scene

- **Goal:** Build the zero-dependency 2:1 isometric SVG kit (`dashboard/src/iso/`) with CSS token palette (`--pg-iso-top/left/right`, `color-mix` severity tones, 7% hard-edged contact polygons), rebuild `ArchitectureSection` to match `dashboard/design/reference/architecture-reference.svg` (`U=56`, `1177x710`, 6 gates `Sources -> Parse -> Detect -> Score -> Record -> Act`, `23` rules / `5` secret detectors / `70` threshold from `rules/*`), bottom-left heading & controls, top-right packet legend, `>=1024px` SVG + `<1024px` 6-gate Flat list, and enforce all Section 7 Playwright gates.
- **Files changed:**
  - `dashboard/src/styles/tokens.css` (added `--pg-iso-top/left/right/rail/packet-*/notch-*` for dark, light, `.pg-force-dark`, and `@media (forced-colors: active)`).
  - Created: `dashboard/src/iso/kit.tsx`, `dashboard/src/iso/__tests__/kit.test.ts`, `dashboard/src/iso/architecture/graph.ts`, `dashboard/src/iso/architecture/__tests__/graph.test.ts`, `dashboard/src/iso/architecture/ArchitectureIso.tsx`, `dashboard/scripts/verifyIsoGates.mjs`, and screenshots `dashboard/docs/screenshots/r2/{1440-light,1440-dark,1024-light,1024-dark,768-dark}/*.png`.
  - Updated: `dashboard/src/features/landing/components/ArchitectureSection.tsx` (replaced WebGL canvas with `<ArchitectureIso />`, top-right packet legend, bottom-left copy/controls + gate node popover, and responsive `<1024px` / `#architecture-flat` 6-gate list) & `src/three/scenes/ArchitectureFlow3D/graph.ts` (re-export stub pending R4 removal).
  - Deleted: `dashboard/src/three/scenes/ArchitectureFlow3D/index.tsx` & duplicate `graph.test.ts`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files, 16 passed`, `exit 0` including `kit.test.ts` and `graph.test.ts`)
  - `npm run build` + `node scripts/checkManifest3D.mjs` -> **PASS** (`isolationPassed: true`, `ArchitectureFlow3D` WebGL chunk eliminated cleanly, remaining lazy 3D chunks `241.70 KiB gz`, `landingStaticClosureGzKb: 249.73`)
  - `node scripts/verifyIsoGates.mjs r2` -> **PASS** (`ISO_GATES_OK`):
    - `1440-light`: `minEffFontPx: 14.17` (>=12), `labelLabelOverlaps: []`, `labelGateOverlaps: []`, `overlayOverlaps: []`, `widthFill: 0.97`, `heightFill: 0.966`, `gapTopPx: 6.9`, `gapBottomPx: 17`, contrast `outlineVsCanvas: 3.57`, `outlineVsIsoTop: 3.84`, `titleVsPanel: 16.82`, `mutedVsPanel: 6.81`.
    - `1440-dark`: `minEffFontPx: 14.17`, zero overlaps, contrast `outlineVsCanvas: 4.26`, `outlineVsIsoTop: 3.04`, `outlineVsPanel: 3.82`, `titleVsPanel: 13.84`, `mutedVsPanel: 6.49`.
    - `1024-light` & `1024-dark`: `scale: 0.828`, `minEffFontPx: 12.0` (>=12), zero overlaps (`labelLabelOverlaps: []`, `labelGateOverlaps: []`, `overlayOverlaps: []`), `widthFill: 0.965`, `heightFill: 0.961`.
    - `768-dark`: `hasSvg: false` (6-gate Flat list rendered cleanly, zero overflow).
    - Interactive checks passed across 1440/1024: gate card click opens node popover (`Detect stage (3)`), `"Trace a finding"` highlights trace flow, `"Isometric | Flat"` removes SVG cleanly, zero console errors.
- **Visual Inspection Summary (Three Sentences Compared Side-by-Side vs `dashboard/design/reference/architecture-reference.png`):**
  - *What it shows:* The rebuilt `ArchitectureSection` renders six isometric gates (`Sources` through `Act`) along a shared diagonal rail inside the `1177x710` viewBox (`97%` width, `96.6%` height), complete with neutral workflow cubes (`Sources`/`Parse`), Critical and High findings cubes (`Detect`/`Score`), verdigris recorded cubes and lintels (`Record`/`Act`), top-right severity legend, and bottom-left controls.
  - *What is weakest:* In `1440-light/05-architecture-trace.png`, opening a gate's click popover (`Detect stage (3)`) slightly covers part of the `Sources`/`Parse` base plates while active, whereas closing or default landing renders zero overlap anywhere across `1440` and `1024`.
  - *What I changed:* Matching `architecture-reference.py`'s 5-pass draw order (rail -> shadows -> plates -> gates -> labels) and offsetting `IsoLabelCard` `+18px` horizontally (`174x62`, `offsetY: -63`) eliminated neighbor-lintel card overlap caught on first pass (`parse<->gate:sources`), while tightening bottom-left copy height eliminated `1024px` heading collision with Plate 2 (`Detect`).
- **Deviations from spec:** Used crisp light steel-bone `--pg-iso-packet-*` tokens (`#D2E0DD / #9FB3B0 / #768D8A`) in dark mode so neutral workflow cubes stand out clearly against `#1F353D` plates while light mode keeps `#FFFFFF / #DCE6E3 / #C3D3CF` from the reference.
- **Open questions:** None — proceed to **Phase R3** (`HowItWorks` and `AttackPath` isometric SVGs).

### Phase R3 — Rebuild `HowItWorks` & `AttackPath` Isometric SVGs

- **Goal:** Replace `GateSequence3D` and `AttackPath3D` WebGL scenes in `HowItWorksSection` and `IncidentTabsSection` with zero-dependency isometric SVGs built from `dashboard/src/iso/kit.tsx`, using the shared 4-plate diagonal rail geometry while showing distinct real telemetry states (scroll/replay 4-gate sequence with real rule/secret/threshold counts in `HowItWorks`; compromised orange packet stopped at gate vs terminal impact compromise across `Without guard` / `With guard` and 3 incident tabs in `AttackPath`), passing all Section 7 gates at `1440` and `1024` across both themes.
- **Files changed:**
  - Created: `dashboard/src/iso/sequence/sequenceData.ts`, `dashboard/src/iso/sequence/__tests__/sequenceData.test.ts`, `dashboard/src/iso/sequence/HowItWorksIso.tsx`, `dashboard/src/iso/incident/AttackPathIso.tsx`
  - Modified: `dashboard/src/styles/tokens.css` (added CSS `view()` scroll-timeline `.pg-iso-seq-packet` animation and reduced-motion/fallback end pose), `dashboard/src/features/landing/components/HowItWorksSection.tsx`, `dashboard/src/features/landing/components/IncidentTabsSection.tsx`, `dashboard/scripts/verifyIsoGates.mjs`, `dashboard/src/three/scenes/GateSequence3D/sequenceData.ts`
  - Deleted: `dashboard/src/three/scenes/AttackPath3D.tsx`, `dashboard/src/three/scenes/GateSequence3D/index.tsx`, `dashboard/src/three/scenes/GateSequence3D/__tests__/sequenceData.test.ts`
  - Screenshots generated: `dashboard/docs/screenshots/r3/` (`1440-light`, `1440-dark`, `1024-light`, `1024-dark`, `768-dark`)
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files, 15 passed`, `exit 0`)
  - `npm run build` -> **PASS** (`3275 modules`, `1.90s`; `LandingPage` `70.77 kB / 18.06 kB gz`)
  - `node scripts/checkManifest3D.mjs` -> **PASS** (`isolationPassed: true`, `landingStaticClosureGzKb: 249.11`, `lazy3dChunks: []`, `totalLazy3dRawKb: 0`, `totalLazy3dGzKb: 0`)
  - `node scripts/verifyIsoGates.mjs r3` -> **PASS** (`ISO_GATES_OK`):
    - Verified `#architecture`, `#how-it-works`, and `#incidents` across `1440-light`, `1440-dark`, `1024-light`, `1024-dark`, plus `768-dark` (`hasSvg: false` Flat fallback, zero overflow).
    - Zero errors (`errors: []`), zero overlaps (`labelLabelOverlaps: []`, `labelGateOverlaps: []`, `overlayOverlaps: []`), `minEffFontPx`: `12.0` (`#architecture`), `15.35` (`#how-it-works`), `14.56` (`#incidents`), `widthFill: 0.908..0.97`, `heightFill: 0.948..0.966`, contrast `outline >= 3.04`, `text >= 6.49`.
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `git -C d:\pipelineguard diff --stat -- backend security` -> **PASS** (empty; untouched)
- **Visual Inspection Summary:**
  - *`HowItWorks` (3 sentences):* Shows four isometric gates along the shared diagonal rail displaying real counts from `sequenceData.ts` (`23 rules`, `5 detectors`, `70+ fails CI`, `SHA-256`) with a packet traversing the rail under scroll progress (`view()` timeline) or WAAPI replay; weakest point is that only the two endpoint posts (`File` and `Digest`) carry full structural portals while intermediate steps stay flat plates to preserve `1024px` label headroom; what changed is replacing `GateSequence3D` WebGL canvas with crisp light/dark theme-aware SVG geometry, readable card typography (`minEffFontPx >= 15.35`), and an accessible Flat fallback below `1024px`.
  - *`AttackPath` (3 sentences):* Shows the same four-stage attack rail paired with the three incident tabs and `"Without guard | With guard"` toggle, where `"With guard"` activates a verdigris checkpoint portal at stage 2 that halts the orange compromised packet and stamps the real Rule ID and CWE (`PG-WF-019 / CWE-829`, etc.), while `"Without guard"` lets the compromised packet reach the coral terminal plate (`Impact reached`); weakest point is the bottom-left floating status badge sits close to plate 1 in tight dark/light frames though without geometric overlap (`overlayOverlaps: []`); what changed is eliminating the faint wireframe WebGL tunnel in favor of deterministic high-contrast SVG state transitions, crisp card callouts (`minEffFontPx >= 14.56`), and mobile Flat cards under `1024px`.
- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase R4** (remove Three.js, \`@react-three/*\`, \`@types/three\`, \`src/three/\`, manifest checks, and mark \`GATEHOUSE_3D_LAYER_SPEC.md\` superseded).

### Phase R4 — Remove Three.js, 3D Core & Manifest Checks; Supersede Spec

- **Goal:** Uninstall `three`, `@react-three/fiber`, `@react-three/drei`, and `@types/three`, preserve the non-3D incident/rule data assertions inside `src/iso/incident/__tests__/`, delete `dashboard/src/three/`, remove Vite `build.manifest: true` and obsolete 3D manifest/smoke scripts, mark `GATEHOUSE_3D_LAYER_SPEC.md` superseded, and verify zero 3D chunks exist with smaller total `/` and `/app/artifacts` transfer.
- **Files changed:**
  - Created: `dashboard/src/iso/incident/__tests__/incidentData.test.ts` (relocated from `phase4Data.test.ts`, renamed suite to `"AttackPath incident data & rule weight integrity"`)
  - Modified: `dashboard/package.json`, `dashboard/package-lock.json` (`npm uninstall three @react-three/fiber @react-three/drei @types/three`, removed 54 packages), `dashboard/vite.config.js` (removed `build: { manifest: true }`), `GATEHOUSE_3D_LAYER_SPEC.md` (prepended `[SUPERSEDED — 2026-11-27]` banner linking `dashboard/design/GATEHOUSE_3D_REDESIGN.md`; kept in place untracked in repo root)
  - Deleted: `dashboard/src/three/` (entire WebGL core + legacy scene stubs + `core.test.ts` + `phase4Data.test.ts`), `dashboard/scripts/checkManifest3D.mjs`, `dashboard/scripts/verifyPhaseScenes.mjs`, `dashboard/scripts/verifyPhase7Full.mjs`
- **Commands run (PASS / FAIL):**
  - `npm uninstall three @react-three/fiber @react-three/drei @types/three` -> **PASS** (`removed 54 packages, and audited 281 packages`)
  - `git grep -n -E "three|@react-three|HeroGate|GateSequence3D|ArchitectureFlow3D|AttackPath3D|RuleCatalog3D|LedgerChain3D|checkManifest3D" -- dashboard/src/ dashboard/scripts/ dashboard/package.json` -> **PASS** (`0` code/dependency matches)
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`4 test files, 10 passed` across `kit.test.ts`, `graph.test.ts`, `sequenceData.test.ts`, `incidentData.test.ts`)
  - `npm run build` -> **PASS** (`3275 modules`, `1.40s`, `0` Three/3D chunks in `dist/assets/`)
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `git -C d:\pipelineguard diff --stat -- backend security` -> **PASS** (empty; untouched)
- **Measurements (Bundle Comparison vs Pre-Redesign Phase 7 Baseline):**
  - Pre-redesign (3D Phase 7): Landing static closure `249.04 KiB` gz + combined lazy 3D chunks `248.92 KiB` gz (`~497.96 KiB` total `/` JS transfer); `/app/artifacts` chunk `3.09 kB` gz + lazy `LedgerChain3D`/`core` `238.50 KiB` gz; `OverviewPage` `105.75 kB` gz.
  - Post-R4: Entry static closure (`index` + `react` + `ui` + `query`) `178.97 KiB` gz; Landing static closure `249.12 KiB` gz (`LandingPage` `70.77 kB / 18.06 kB` gz inline-including the 3 light SVGs cleanly, `+0.08 KiB` static diff vs `249.04 KiB` while eliminating all **`248.92 KiB` gz** of lazy 3D chunks -> **~50% reduction in total `/` JS transferred**); `OverviewPage` `365.28 kB / 105.75 kB` gz (unchanged, `appOverviewClosureGzKiB: 331.94 KiB`, 0 3D chunks); `/app/artifacts` `8.05 kB / 2.50 kB` gz (`2.44 KiB`, down from `3.09 kB` and zero `238.50 KiB` WebGL fetch). Combined JS+CSS across all `dist/assets/` is now `446.17 KiB` gz total.
- **Deviations from spec:** None. (`LandingPage` chunk alone shifted `15.25 kB -> 18.06 kB` gz strictly because synchronous inline `<svg>` modules live inside `LandingPage` rather than dynamic lazy Three.js chunks, eliminating Suspense layout shift and `248.92 KiB` of runtime Three.js bundles.)
- **Open questions:** None — proceed to **Phase R5** (Final verification gates).

### Phase R5 — Final Verification Gates & End-to-End Evidence

- **Goal:** Upgrade `dashboard/scripts/verifyIsoGates.mjs` with a comprehensive `r5` end-to-end gate pass covering Hero fold height & Web Crypto `Seal`, `DashboardPreviewSection` 3-hotspot click/focus behavior (fixing `onFocus`+`onClick` toggle cancellation spotted during visual inspection), all Section 7 isometric SVG gates (`1440` light/dark, `1024` light/dark), `768` flat fallback & `360x800` mobile overflow, `prefers-reduced-motion: reduce` and `no-preference`, `forced-colors: active`, all 10 `/app/*` routes light/dark (including `/app/artifacts` SHA-256 verification), `tsc`, `lint`, `vitest`, production `vite build`, `verifyRules.ts`, `designmd lint`, and zero `backend/` / `security/` edits.
- **Files changed:**
  - Modified: `dashboard/src/features/landing/components/DashboardPreviewSection.tsx` (aligned hotspot `onFocus` + `onClick` so clicking after hover/focus keeps the selected callout card visible cleanly; Escape / blur / mouseleave dismiss), `dashboard/scripts/verifyIsoGates.mjs` (added `r5` end-to-end route, motion, forced-colors, mobile overflow, hotspot visibility, and asset-isolation checks writing `report.json`)
  - Screenshots generated: `dashboard/docs/screenshots/r5/{1440-dark,1440-light,1024-light,1024-dark,768-dark}/` + `dashboard/docs/screenshots/r5/report.json`
- **Commands run (PASS / FAIL — all run after final edit):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` (`vitest run`) -> **PASS** (`4 test files passed (4)`, `10 passed (10)`: `kit.test.ts` 3, `graph.test.ts` 3, `sequenceData.test.ts` 2, `incidentData.test.ts` 2)
  - `npm run build` (`vite build`) -> **PASS** (`3275 modules transformed`, `1.16s`; `LandingPage-DGYUwWrw.js` `70.75 kB / 18.06 kB` gz, `OverviewPage-CFCR1OOR.js` `365.28 kB / 105.75 kB` gz, `ArtifactsPage-Dam0nO0r.js` `8.05 kB / 2.50 kB` gz, `index-DKDCvdxH.js` `266.06 kB / 84.62 kB` gz, zero Three.js/3D chunks anywhere in `dist/assets/`)
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `node scripts/verifyIsoGates.mjs r5` -> **PASS** (`ISO_GATES_OK`, `exit 0`):
    - **Section 7 SVG Gates (`#architecture`, `#how-it-works`, `#incidents` at `1440-light`, `1440-dark`, `1024-light`, `1024-dark`):** `labelLabelOverlaps: []`, `labelGateOverlaps: []`, `overlayOverlaps: []`, `errors: []`; `minEffFontPx`: `14.17–18.13` (`1440`) and `12.0–15.35` (`1024`); fill ratios `widthFill: 0.908–0.97`, `heightFill: 0.948–0.966`, `gapTopPx <= 12.3`, `gapBottomPx <= 21`; WCAG luminance contrast `outlineVsCanvas >= 3.57`, `outlineVsIsoTop >= 3.04`, `outlineVsPanel >= 3.82`, `titleVsPanel >= 13.84`, `mutedVsPanel >= 6.49`.
    - **Responsive Fallbacks & `360px` Mobile:** `768-dark` `hasSvg: false`, Flat controls >= 15, `overflow: false`; `360x800` across `/`, `/app`, `/app/findings`, `/app/artifacts`, `/app/pipelines`: `overflow: false` (`scrollWidth: 360`, `innerWidth: 360`), rendered `svgScenes: 0`, zero console errors.
    - **Hero & Preview (`1440-dark`, `1440-light`):** Hero code panel `top: 389, bottom: 802` (`< 900` fold), `"Show fix"` cleanly resolves findings and stamps Web Crypto `Seal` (`Verified 7d915c444e1b`); `#preview` shows 3 verdigris hotspots (`Ranked queue`, `Evidence drawer`, `Audit log`), every click opens `role="status"` callout card cleanly.
    - **Motion & Accessibility:** `reducedMotion: "reduce"` + `reducedMotion: "no-preference"` (`Show sequence again` clicked cleanly) + `forcedColors: "active"` (`textLen: 998`) all completed with `errors: []`.
    - **All 10 `/app/*` Routes (Dark & Light):** `/app`, `/app/findings`, `/app/incidents`, `/app/workflows`, `/app/secrets`, `/app/artifacts` (Web Crypto `"Compute hash from input"` -> `"Verify digest"` -> `MATCH · PASS` + `Seal`), `/app/pipelines`, `/app/runs`, `/app/audit`, `/app/settings` -> `errors: []`, `allBadAssets: []`.
  - `npx --yes --package=@google/design.md designmd lint d:\pipelineguard\DESIGN.md` -> **PASS** (`errors: 0, warnings: 25, infos: 1`)
  - `git -C d:\pipelineguard diff --stat -- backend security` -> **PASS** (empty; untouched)
- **Visual Inspection Summary (`r5/` Screenshots Opened via `read_file`):**
  - *Hero & Preview (3 sentences):* Above the `1440x900` dark fold (`00-fold.png`), the pulled-up single-column Hero (`top: 389, bottom: 802`) renders the sample workflow code, 5 critical/high/low findings cards, and the `"Show fix"` Web Crypto `Verified` seal (`01-hero-fixed.png`), while `DashboardPreviewSection` (`07-preview.png`) frames one flat `/app` Overview capture per theme with 3 verdigris ring hotspots; weakest point is the open `"Audit log"` callout card in `07-preview.png` hovers near the chart bottom-left numeric axis until dismissed by blur/Escape; what changed in R5 is fixing `onFocus`+`onClick` handler cancellation so clicking any ring leaves its callout reliably open and legible in both dark and light themes.
  - *Isometric Scenes & `/app/artifacts` (3 sentences):* `Architecture` (`1440-light/05-architecture.png`), `HowItWorks` (`1440-dark/04-how-it-works.png`), and `AttackPath` (`1024-dark/02-incidents-guard.png`) maintain matching plate aspect, diagonal rail continuity, 3-tone shading, and zero overlapping card geometry, while `/app/artifacts` (`1440-dark/10-artifacts.png`) presents the clean fail-closed Web Crypto SHA-256 matcher (`MATCH · PASS`) and session log without Three.js overhead; weakest point is slight dense label stacking on `1024px` tablet scenes where `Architecture` sits right at the `12.0px` effective font floor; what changed across R0–R5 is eliminating all `248.92 KiB gz` of WebGL bundles while achieving `>= 3.04:1` outline contrast and `>= 6.49:1` text contrast across every gate.
- **Deviations from spec:** None.
- **Open questions:** None — all phases (`Step 0`, `R0`–`R5`) complete cleanly.

### Dashboard Step 0 — Locate & Commit Dashboard Redesign Brief and Overview References

- **Goal:** Locate the new dashboard redesign brief and overview reference files, preserve originals in place, copy them to `dashboard/design/` and `dashboard/design/reference/`, record source paths and the intentional SVG omission under Assumptions, and commit.
- **Files changed:**
  - Copied: `dashboard/design/GATEHOUSE_DASHBOARD_REDESIGN.md` (from `d:\pipelineguard\GATEHOUSE_DASHBOARD_REDESIGN.md`), `dashboard/design/reference/overview-reference-light.png` (from `d:\pipelineguard\overview-reference-light.png`), `dashboard/design/reference/overview-reference-dark.png` (from `d:\pipelineguard\overview-reference-dark.png`), `dashboard/design/reference/overview-reference.py` (from `d:\pipelineguard\overview-reference.py`).
  - Updated: `dashboard/docs/BUILD_TRACKER.md` (`R5` commit hash `8da969f`, added `Dashboard Step 0` and `D0`–`D5` rows + Assumptions).
- **Commands run (PASS / FAIL):**
  - Recursive search across `d:\pipelineguard`, `Downloads`, and `Desktop` + SHA-256 verification -> **PASS** (found newest copies at repo root; identical copies inside `C:\Users\Jeevan\Downloads\files (1).zip`).
- **Deviations from spec:** `overview-reference-light.svg` and `overview-reference-dark.svg` were not present on disk and were intentionally omitted per user instruction (Option 2); `overview-reference.py` regenerates them if ever needed.
- **Open questions:** None — proceed to **Phase D0** (capture all `/app/*` pages across `1440`, `1024`, `768`, `360` in light & dark themes and record Section 4 verdicts).

### Phase D0 — Visual Audit of All `/app/*` Pages & Viewports

- **Goal:** Capture every `/app/*` page at `1440`, `1024`, `768`, and `360` across light and dark themes (`80` screenshots in `dashboard/docs/screenshots/d0/`), inspect the screenshots side-by-side against `GATEHOUSE_DASHBOARD_REDESIGN.md` §4 & `overview-reference-{light,dark}.png`, and record per-page verdicts.
- **Files changed:**
  - Created: `dashboard/scripts/verifyDashboardGates.mjs`, `dashboard/docs/screenshots/d0/{1440,1024,768,360}-{dark,light}/{01..10}-*.png` (`80` screenshots) + `dashboard/docs/screenshots/d0/report.json`
- **Commands run (PASS / FAIL):**
  - `node scripts/verifyDashboardGates.mjs d0` -> **PASS** (`DASHBOARD_GATES_OK`, `exit 0`; audit capture mode)
  - Baseline failures detected automatically (`report.json`):
    - `/app` Overview at `1440-dark` & `1440-light`: `hasOpenEvidenceButton: false`, `openEvidenceAboveFold: false`, `hasRunRiskChart: true` despite only `4` runs / `2` dates (`< 5` points threshold).
    - `/app/workflows` (`04-workflows`): `minFont=11` across all 8 matrix configs (`CWE-xx` / subtext below 12px floor).
    - `/app/pipelines` (`07-pipelines`): `clipped=10` at `768` and `clipped=4` at `360` without tooltips (`github.com/org/...`).
    - Contrast baseline (`1440-dark` / `1440-light`): `textVsCanvas` `15.44 / 15.61`, `mutedVsCanvas` `7.24 / 6.32`, `lineStrongVsCanvas` `4.26 / 3.57` (tokens pass base contrast, UI hierarchy & density need rebuild).
- **Visual Overview Comparison vs `overview-reference-{dark,light}.png` (3 Sentences):**
  - *What it shows:* The current `/app` Overview splits the top half into two flat equal-weight cards (`Needs attention` vs `Open now` with a green `"Connect repository"` button) and dedicates the bottom ~370px to a nearly flat two-point `"Mean finding risk by date"` line chart.
  - *What is weakest:* Titles in `Needs attention` truncate mid-word (`"AWS Access Key ID pattern detected ..."`, collapsing to single letters like `"A"` / `"P.."` at `1024px`), there is no featured top row or `"Open evidence"` primary button above the fold, no `"Pipeline risk against the gate"` bullet bar or `"Recent decisions"` panel, and the sidebar/TopBar squeezes page titles to `"Overvie..."` at `768px` and `"Over..."` at `360px`.
  - *What changed:* Captured and quantified all 80 baseline states cleanly into `d0/` and established exact Section 4 rebuild targets for D1–D4.
- **Per-Page Verdict Table (Against Section 4 Visual Polish & Layout Rules):**

| Route / Area | Visual Findings & Gaps Found | Verdict (Phase) |
| --- | --- | --- |
| Shell & TopBar | `768px` keeps wide 232px sidebar and `360px` keeps `Connected` + `⌘K` pills, clipping `<h1>` to `"Overvie..."` / `"Find..."`; `"Connect repository"` is missing as a secondary TopBar button. | **Polish** (`D1` / `D2`) |
| `/app` (`Overview`) | Fails every §1 item: equal cards, `< 5`-point line chart wasting 370px, primary `"Connect repository"` inside `"Open now"`, truncated rows without severity edges/age bars, missing featured offending-line row, missing gate bullet bar & recent decisions. | **Rebuild** (`D2`) |
| `/app/findings` | Table duplicates ID (`EVT-PG-002 PG-SEC-001` + ID below) with no description title, no 3–4px left severity edges, no age bars, no outlined pipeline chip, no featured row; drops 4 columns at `360px`. | **Rebuild** (`D3`) |
| `/app/incidents` | Header card + plain `FindingsTable` lacking left severity edge, featured critical incident callout, mono chips, and age bars. | **Rebuild** (`D3`) |
| `/app/pipelines` | Renders misleading green `"Active"` badges even on pipelines with Critical score `92`/`84`; misses risk bar with `Gate 70` marker and `"None open"` check rule; repository URLs clip without tooltips at `768`/`360`. | **Rebuild** (`D3`) |
| `/app/workflows` | Violations: `minFont=11` (`< 12px` gate failure), missing 3–4px left severity edge strips, uniform cell hierarchy, needs clean mobile stack. | **Polish** (`D4`) |
| `/app/secrets` | **Bug found:** Displays `"Secret findings (0) - No findings recorded"` despite an open `source: "secret"` / `PG-SEC-001` event in `/api/events`; empty state lacks `120px` isometric gate + single action; policy table lacks severity edge strips & `>=12px` chips. | **Fix + Polish** (`D4`) |
| `/app/artifacts` | Recorded tamper list uses plain border cards without severity edges; strengthen 12-char mono digest chips + copy + clear `MATCH` / `MISMATCH` visual state. | **Polish** (`D4`) |
| `/app/runs` | Missing left status edge bars, mono chips for run/pipeline IDs, right-aligned tabular durations/times, and `120px` isometric empty state. | **Polish** (`D4`) |
| `/app/audit` | Uses generic `#1` table instead of a record list (`actor`, status transition, relative time with ISO tooltip); lacks `120px` isometric empty state. | **Rebuild / Polish** (`D4`) |
| `/app/settings` | Diagnostic connection test works, polish diagnostic response metadata as plain aligned rows and ensure clean spacing/focus states. | **Polish** (`D4`) |

- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase D1** (`DESIGN.md` amendments + lint, and shared Gatehouse primitives under `src/ui/` & `src/features/`).

### Phase D1 — Shared Gatehouse Primitives, Shell Polish & `DESIGN.md` Amendments

- **Goal:** Apply the three Section 6 amendments to `DESIGN.md` (`0` errors on `designmd lint`), resolve the responsive TopBar/sidebar title clipping seen at `768px` and `360px` plus `11px` floor issues on `Seal`, and build the reusable Gatehouse primitives (`MonoChip`, `AgeBar`, `EvidenceCodePanel`, `SeverityEdgeRow`, `PipelineRiskList`, `DecisionList`, `IsoEmptyGate` ~120px, honest `extractOffendingLine` / `groupPipelineRiskSummaries` / `formatAuditTransitionSummary` utilities).
- **Files changed:**
  - Modified: `DESIGN.md` (Section 6 amendments under `Dashboard patterns` and `Charts`), `dashboard/src/features/findings/utils.ts`, `dashboard/src/ui/Button.tsx` (`data-variant` attribute), `dashboard/src/ui/Seal.tsx` (`text-[12px]` floor), `dashboard/src/ui/Panel.tsx` (`IsoEmptyGate` inside `EmptyState`), `dashboard/src/ui/index.ts`, `dashboard/src/features/shell/TopBar.tsx` (secondary `"Connect repository"` support, mobile/tablet truncation fix), `dashboard/src/features/shell/DashboardShell.tsx` (`56px` compact icon rail at `640px–1023px`, wired TopBar `onOpenConnect`).
  - Created: `dashboard/src/ui/IsoEmptyGate.tsx`, `dashboard/src/ui/GatehouseElements.tsx`, `dashboard/src/features/findings/__tests__/utils.test.ts`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` (`vitest run`) -> **PASS** (`5 test files passed (5)`, `13 passed (13)` including 3 new `utils.test.ts` cases covering `extractOffendingLine` honest `null` fallback, `groupPipelineRiskSummaries`, `getAgeFillFraction`, and `formatAuditTransitionSummary`)
  - `npm run build` -> **PASS** (`3277 modules`, `1.80s`)
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `npx --yes --package=@google/design.md designmd lint d:\pipelineguard\DESIGN.md` -> **PASS** (`errors: 0, warnings: 25, infos: 1`)
  - `git -C d:\pipelineguard diff --stat -- backend security dashboard/src/services/api.ts` -> **PASS** (empty; untouched)
- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase D2** (rebuild `/app` Overview to match `overview-reference-{light,dark}.png` and brief §§1–3).

### Phase D2 — Rebuild `/app` Overview to Match Reference

- **Goal:** Rebuild `/app` Overview (`OverviewPage.tsx`, `NeedsAttentionQueue.tsx`, `FindingDrawer.tsx`, `TopBar.tsx`, and `utils.ts`) to match `overview-reference-light.png` & `overview-reference-dark.png`: cardless posture headline + 4 right-aligned text metrics + 12px stacked severity bar & aligned labels, 8-col Needs attention with featured offending-line row (`Open evidence` sole primary button, `Mark resolved` secondary + undo toast, `J`/`K`/`Enter`/`Esc` keyboard navigation) + 2-line `SeverityEdgeRow` items, 4-col `"Pipeline risk against the gate"` (`CI_GATE_THRESHOLD = 70`) + `"Recent decisions"`, conditional run-risk chart hidden when `< 5` date points exist, and secondary `"Connect repository"` in TopBar.
- **Files changed:**
  - Modified: `dashboard/src/features/findings/utils.ts` (`splitFindingDescription`), `dashboard/src/features/findings/__tests__/utils.test.ts`, `dashboard/src/features/findings/components/FindingDrawer.tsx` (omits code panel when no real offending line exists), `dashboard/src/features/shell/DashboardShell.tsx`, `dashboard/src/features/shell/TopBar.tsx` (fixed `inline-grid` CSS override hiding Connect repository cleanly below `md`), `dashboard/src/features/findings/components/NeedsAttentionQueue.tsx`, `dashboard/src/features/overview/OverviewPage.tsx`, `dashboard/scripts/verifyDashboardGates.mjs`.
  - Screenshots generated: `dashboard/docs/screenshots/d2/{1440,1024,768,360}-{dark,light}/01-overview.png` + `report.json`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files`, `13 passed`)
  - `npm run build` -> **PASS** (`3277 modules`, `910ms`, `OverviewPage` `371.06 kB / 107.59 kB` gz)
  - `node scripts/verifyDashboardGates.mjs d2` -> **PASS** (`DASHBOARD_GATES_OK`, strict mode across all 8 configs `1440/1024/768/360 x dark/light`):
    - `overflow: false` (`scrollW === vw`, including `360 === 360`), `primaryButtonCount: 1` (`"Open evidence"`), `minFontPx: 12`, `clippedWithoutTitle: []`, `hasRunRiskChart: false`, `keyboardNavOk: true` (`j`, `k`, `Enter`, `Escape`).
    - `openEvidenceBottomPx: 499` (`<= 900` fold on `1440x900`), `533` (`<= 768` on `1024x768`).
    - Contrast (`dark` / `light`): `textVsCanvas` `15.44 / 15.61`, `mutedVsCanvas` `7.24 / 6.32`, `lineStrongVsCanvas` `4.26 / 3.57`.
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `git diff --stat -- backend security dashboard/src/services/api.ts` -> empty
- **Visual Overview Comparison vs `overview-reference-{dark,light}.png` (3 Sentences):**
  - *What it shows:* Both `d2/1440-dark/01-overview.png` and `d2/1440-light/01-overview.png` render the cardless 28px posture headline, 4 plain stats (`Open`, `Pipelines`, `Runs`, `Critical`), aligned severity bar + labels, 8-column `Needs attention` with the tinted featured secret finding (`EVT-PG-002` + line 14 dark code panel + `Open evidence` primary button + `Mark resolved` + `J and K move, Enter opens`) above three severity-edge secondary rows, and the 4-column `Pipeline risk against the gate` (`Gate 70`) + `Recent decisions` stack (`360px` mobile renders cleanly with unclipped `"Overview"` title and zero horizontal scroll).
  - *What is weakest:* Secondary row 1 (`PG-WF-006`) description still ellipsizes past ~58 characters on narrow `768px`/`360px` screens (with full text preserved cleanly in `title` tooltip and drawer), and `"View all pipelines"` footer link on `Pipeline risk against the gate` only appears when more than 5 pipelines exist to preserve reference vertical parity.
  - *What changed:* Replaced equal-weight side-by-side summary cards and the `< 5`-point line chart with the featured triage queue, moved `"Connect repository"` to TopBar secondary, rebuilt aligned stacked legend percentages, and fixed responsive `TopBar` visibility wrappers (`363px -> 360px`).
- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase D3** (rebuild `/app/findings`, `/app/incidents`, and `/app/pipelines`).

### Phase D3 — Rebuild Findings, Incidents & Pipelines

- **Goal:** Extract shared `FeaturedFindingCard.tsx` and rebuild `FindingsTable.tsx`, `FindingsPage.tsx`, `IncidentsPage.tsx`, and `PipelinesPage.tsx` around Section 4 rules (`3–4px` left severity edges, `MonoChip`, `AgeBar`, right-aligned tabular numbers, featured priority finding/incident with real offending line + `Open evidence` sole primary CTA, risk bullet bar vs `CI_GATE_THRESHOLD`, verdigris check only on zero-open pipelines, tooltipped repository URLs, and responsive mobile rows).
- **Files changed:**
  - Created: `dashboard/src/features/findings/components/FeaturedFindingCard.tsx`
  - Modified: `dashboard/src/features/findings/components/NeedsAttentionQueue.tsx` (reuses `FeaturedFindingCard`), `dashboard/src/features/findings/components/FindingsTable.tsx`, `dashboard/src/features/findings/FindingsPage.tsx`, `dashboard/src/features/incidents/IncidentsPage.tsx`, `dashboard/src/features/pipelines/PipelinesPage.tsx`.
  - Screenshots generated: `dashboard/docs/screenshots/d3/{1440,1024,768,360}-{dark,light}/{02-findings,03-incidents,07-pipelines}.png` + `report.json`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files`, `13 passed`)
  - `npm run build` -> **PASS** (`3278 modules`, `893ms`)
  - `node scripts/verifyDashboardGates.mjs d3` -> **PASS** (`DASHBOARD_GATES_OK`, strict mode across all 8 configs `1440/1024/768/360 x dark/light`: `overflow: false`, `primaryButtonCount: 1`, `minFontPx: 12`, `clippedWithoutTitle: 0`, `errors: 0`).
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `git diff --stat -- backend security dashboard/src/services/api.ts` -> empty
- **Visual Inspection Summary (Three Sentences per Changed Page vs Reference & §4):**
  - *Findings (`d3/1440-{dark,light}/02-findings.png`, `360-dark/02-findings.png`):* Shows the URL-filtered chip bar, highlighted `FeaturedFindingCard` (`EVT-PG-002` + line 14 snippet + `Open evidence`), and sortable sticky table with 3px left severity edges, `15px` headlines, `MonoChip` pipelines, right-aligned Risk & `AgeBar`, plus `SeverityEdgeRow` mobile cards at `360px`; weakest point is row descriptions still clamp at wide desktop widths on long copy (with full text preserved on hover `title` and drawer); what changed is replacing raw duplicate IDs and stripped mobile tables with severity edges, age bars, featured snippet card, and `>= 12px` mono lines.
  - *Incidents (`d3/1440-{dark,light}/03-incidents.png`):* Shows a cardless containment header with tabular Critical/High counts (`2 Critical / 1 High`), the featured top active incident card with offending line evidence, and the severity-edge triage table below; weakest point is when filtering reveals the same top incident in both the featured card and first table row, trading slight vertical repetition for fast `Open evidence` / `Mark resolved` access above the fold; what changed is removing the boxed `"Active high-severity incidents"` summary card and wiring `FeaturedFindingCard` + `FindingDrawer`.
  - *Pipelines (`d3/1440-{dark,light}/07-pipelines.png`, `768-light/07-pipelines.png`):* Shows connected repository cards ordered by highest open score with `3px` severity/pass left edges, `MonoChip` pipeline IDs, honest `N open` vs `✓ None open` badges, dashed `Gate 70` risk bullet bars, and tooltipped repo links (`View findings` on risky repos); weakest point is URL strings still truncate on 2-column `768px` cards (`https://github.com/org/data-pipeli...`) though zero un-tooltipped clipping remains (`clippedWithoutTitle: 0`); what changed is eliminating misleading green `"Active"` badges on critical repos and surfacing real open finding risk against `CI_GATE_THRESHOLD`.
- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase D4** (`/app/workflows`, `/app/secrets`, `/app/artifacts`, `/app/runs`, `/app/audit`, `/app/settings`, plus empty/loading/error polish).

### Phase D4 — Workflows, Secrets, Artifacts, Runs, Audit Log, Settings & States

- **Goal:** Apply Section 4 visual polish, 3px left severity/status edges, `MonoChip` IDs, `>= 12px` floor, right-aligned tabular numerals, isometric `~120px` empty states (`IsoEmptyGate`), responsive `< 768px` layouts, and fix the `SecretsPage` event filter bug (`source === "secret"` / `PG-SEC-`).
- **Files changed:**
  - Modified: `dashboard/src/features/workflows/WorkflowsPage.tsx`, `dashboard/src/features/secrets/SecretsPage.tsx` (`isSecretSecurityEvent` fix + severity edges + `MonoChip`), `dashboard/src/features/artifacts/ArtifactsPage.tsx` (`DigestCopyChip` for MATCH & MISMATCH, 4px edge outcome card, `SeverityEdgeRow` tamper list, `IsoEmptyGate` empty prompt), `dashboard/src/features/runs/RunsPage.tsx` (status edges, `MonoChip`, right-aligned durations & relative time, mobile cards), `dashboard/src/features/audit/AuditLogPage.tsx` (rebuilt as decision record list with actor `MonoChip`, transition summary, relative time + ISO tooltip, sort toggle), `dashboard/src/features/settings/SettingsPage.tsx` (plain aligned diagnostics table), `dashboard/scripts/verifyDashboardGates.mjs`.
  - Screenshots generated: `dashboard/docs/screenshots/d4/{1440,1024,768,360}-{dark,light}/{04-workflows,05-secrets,06-artifacts,08-runs,09-audit,10-settings}.png` + `report.json`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files`, `13 passed`)
  - `npm run build` -> **PASS** (`3278 modules`, `866ms`)
  - `node scripts/verifyDashboardGates.mjs d4` -> **PASS** (`DASHBOARD_GATES_OK`, strict mode across all 8 configs `1440/1024/768/360 x dark/light` x 6 pages = `48` captures: `overflow: false`, `primaryButtonCount <= 1`, `minFontPx: 12`, `clippedWithoutTitle: 0`, `errors: 0`).
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `git diff --stat -- backend security dashboard/src/services/api.ts` -> empty
- **Visual Inspection Summary (`d4/` Light, Dark & 360px Captures):**
  - *Workflows (`04-workflows`):* Shows filterable AST rules (`23 active`) with 3px left severity edges, `MonoChip` rule ID + action pills, `12px` CWE labels (fixing the D0 `11px` floor), and responsive card rows on `360-dark`; weakest point is multi-line descriptions still stretch vertical scan height across 23 rows on mobile; what changed is removing 11px text, adding severity strips, mono chips, and mobile card stack.
  - *Secrets (`05-secrets`):* Now surfaces real `source: "secret"` / `PG-SEC-001` findings (`EVT-PG-002`, Risk `92`) inside `FindingsTable` cleanly above the 5 severity-edged pattern policy rows (`private-key`, `aws-access-token`, `github-pat`, `stripe-access-token`, `generic-api-key`); weakest point is long regex patterns like `generic-api-key` wrap across two mono lines at narrow column widths; what changed is fixing `isSecretSecurityEvent` plus adding `3px` severity edges, `MonoChip` IDs, and `< 768px` mobile rows.
  - *Artifacts (`06-artifacts`):* Keeps the Web Crypto SHA-256 form with sole `Verify digest` primary CTA beside an empty-state/tamper outcome panel (`PG-ART-001` rendered as clickable `SeverityEdgeRow` with `3d` `AgeBar`); weakest point is the default pre-verify prompt shows plain guidance when `artifactFindings.length > 0` (saving `IsoEmptyGate` for true zero-tamper empty states); what changed is upgrading outcome styling to `4px`-edged tint cards, adding copyable 12-char `DigestCopyChip` on mismatch states too, and unifying tamper rows via `SeverityEdgeRow`.
  - *Runs & Audit log (`08-runs`, `09-audit`):* Runs now renders 3px status edges, `MonoChip` pipeline pills, and right-aligned tabular durations (`0s`, `2m 0s`) and relative start times, while Audit log renders a clickable decision record list with check shapes, actor `MonoChip`, transition summary, and `Newest first` toggle; weakest point is `Audit decisions` wraps actor chips below long transition phrases on `360px` mobile; what changed is replacing raw `#1` tables with right-aligned tabular numbers, status edges, and scannable decision records.
  - *Settings (`10-settings`):* Renders backend diagnostics, theme selector, and loopback/JWT login form with `Sign in` as the sole primary CTA; weakest point is the diagnostics table hides until `"Run connection test"` is clicked; what changed is flattening the diagnostics table header and aligning response time / request ID columns as plain tabular rows per `DESIGN.md`.
- **Deviations from spec:** None.
- **Open questions:** None — proceed to **Phase D5** (complete verification suite across all 10 routes, empty/error/loading/motion/forced-colors/CLS gates, and final documentation).

### Phase D5 — Full Dashboard Playwright Verification & Final Audit

- **Goal:** Verify every Section 5 gate (`overflow`, `primaryButtonCount <= 1`, `>= 12px` font floor, contrast `>= 4.5 / >= 3.0`, Overview fold, `< 5` chart omission, keyboard `j`/`k`/`Enter`/`Esc`, focus rings, `reducedMotion: "reduce"`, `forcedColors: "active"`, empty state `IsoEmptyGate`, HTTP 500 `ErrorPanel`, Artifacts Web Crypto `MATCH`/`MISMATCH` 12-char digest copy, delayed-load `CLS <= 0.1`, and zero console errors) across all `10` `/app/*` routes, inspect final screenshots, and close out `BUILD_TRACKER.md`.
- **Files changed:**
  - Modified: `dashboard/src/features/findings/__tests__/utils.test.ts` (added `isSecretSecurityEvent` unit test), `dashboard/scripts/verifyDashboardGates.mjs` (added `runD5ExtendedGates`), `dashboard/docs/BUILD_TRACKER.md`.
  - Artifacts verified: `dashboard/docs/screenshots/d5/{1440,1024,768,360}-{dark,light}/01-overview.png .. 10-settings.png`, `d5/1440-dark/{06-artifacts-match,06-artifacts-mismatch,11-empty-runs,12-error-state}.png`, and `d5/report.json`.
- **Commands run (PASS / FAIL):**
  - `npx tsc --noEmit` -> **PASS** (`exit 0`)
  - `npm run lint` -> **PASS** (`exit 0`)
  - `npm test` -> **PASS** (`5 test files`, `14 passed` in `1.52s`)
  - `npm run build` -> **PASS** (`3278 modules`, `908ms`, `OverviewPage` `369.42 kB` / `107.17 kB` gz, `LandingPage` `67.66 kB` / `17.22 kB` gz, `index` `265.97 kB` / `84.58 kB` gz)
  - `node scripts/verifyDashboardGates.mjs d5` -> **PASS** (`DASHBOARD_GATES_OK`; `8` configs x `10` routes = `80` checks: `overflow: false`, `minFontPx: 12`, `smallFontsCount: 0`, `clippedWithoutTitle: []`, `primaryButtonCount <= 1`, dark contrast `15.44 / 7.24 / 4.26` & light `15.61 / 6.32 / 3.57`, Overview `openEvidenceBottomPx: 499` at `1440x900` and `533` at `1024x768`, `hasRunRiskChart: false`, `focusInfo` `solid` `2px` outline on `Mark resolved`, `findingsKeyboardOk: true`, `artifactsCopyBtnCount: 4`, `hasEmptyGateSvg: true`, `delayedLoadCls: 0.0788`, `reducedMotion` & `forcedColors` zero errors/overflow).
  - `npx tsx scripts/verifyRules.ts` -> **PASS** (`ALL RULE ENGINE FIXTURE TESTS PASSED`)
  - `npx --yes --package=@google/design.md designmd lint d:\pipelineguard\DESIGN.md` -> **PASS** (`errors: 0`, `warnings: 25`, `infos: 1`)
  - `git -C d:\pipelineguard diff --stat -- backend security dashboard/src/services/api.ts` -> **PASS** (empty; untouched)
- **Visual Inspection Summary (`d5/` Light, Dark, 360px & Interactive/State Captures):**
  - *Overview (`01-overview`, `1440-dark`, `1440-light`, `360-dark` vs reference):* Shows the cardless `28px` posture headline, 4 plain stats, `12px` stacked severity bar with aligned legend, featured `EVT-PG-002` card with real snippet and primary `Open evidence` CTA above the fold, `Pipeline risk against the gate` bullets against dashed `Gate 70`, and `Recent decisions`; weakest point on `360-dark` is secondary row title ellipses (`Pwn-reques...`) and horizontal scroll inside the inline snippet block, with zero viewport overflow (`scrollW = 360`); what changed is complete parity across light and dark themes with `overview-reference-light.png` and `overview-reference-dark.png`.
  - *Findings (`02-findings`, `1440-dark`):* Shows severity/status filter chips above the priority `EVT-PG-002` featured card and density-switchable `5 findings` table with `3px` severity strips, `MonoChip` pipeline badges, and right-aligned tabular Risk/Age columns; weakest point is long event titles in column 1 truncate near `50` characters (tooltipped via `title`); what changed in D5 is verifying keyboard `j`/`Enter`/`Escape` drawer navigation directly on `/app/findings`.
  - *Artifacts MATCH / MISMATCH (`06-artifacts-match`, `06-artifacts-mismatch`):* Renders the Web Crypto SHA-256 form beside `4px`-edged pass (`MATCH · PASS`) and critical (`MISMATCH · BLOCK`) outcome boxes containing 12-char `DigestCopyChip` pills (`Verified 879418378dda`, `Expected 000000000000`, `Computed 879418378dda`) plus `PG-ART-001` tamper row and `Session verification log`; weakest point is the expected hex input field scrolls horizontally inside the input on 64-char hashes; what changed is automated end-to-end Playwright verification of both states and all 4 copy buttons.
  - *Empty & Error States (`11-empty-runs`, `12-error-state`):* Empty Runs renders the `120x90` isometric gatehouse SVG (`IsoEmptyGate`) inside `"No runs recorded"`, while Error Overview renders the `Unable to load data / Simulated database outage / Request ID: req-mwyu9oa5-2nx8 / Try again` alert above intact page chrome instead of blanking the route; weakest point on HTTP 500 with zero fallback events is the error banner sits above default empty posture text; what changed is automated Playwright verification of both `IsoEmptyGate` and recoverable `ErrorPanel` states.
- **Deviations from spec:** None.
- **Open questions:** None — all Dashboard Redesign phases (`D0`–`D5`) complete.

## 3. Assumptions

| Assumption / Spec Mismatch | Verification Method | Result |
| --- | --- | --- |
| Spec path `dashboard/design/DESIGN.md` & `dashboard/design/GATEHOUSE_3D_LAYER_SPEC.md` | Checked `Test-Path dashboard\design\*` vs repo root | Paths in `dashboard/design/` do not exist; actual specs live at `d:\pipelineguard\DESIGN.md` and `d:\pipelineguard\GATEHOUSE_3D_LAYER_SPEC.md`. |
| Step 0 file search (`GATEHOUSE_3D_REDESIGN.md`, `architecture-reference.{svg,png,py}`, plus `DESIGN.md`, `GATEHOUSE_3D_LAYER_SPEC.md`, `BUILD_TRACKER.md`) | Recursive case-insensitive scan across repo root, `dashboard/`, `Downloads`, and `Desktop` + SHA-256 verification | All 4 new files found with identical timestamps & SHA-256 in both repo root and `C:\Users\Jeevan\Downloads\`: (1) `GATEHOUSE_3D_REDESIGN.md` (`8,747` B, `2026-11-27 13:43:40`) -> copied to `d:\pipelineguard\dashboard\design\GATEHOUSE_3D_REDESIGN.md`; (2) `architecture-reference.svg` (`28,531` B, `13:43:43`) -> `d:\pipelineguard\dashboard\design\reference\architecture-reference.svg`; (3) `architecture-reference.png` (`83,154` B, `13:43:45`) -> `d:\pipelineguard\dashboard\design\reference\architecture-reference.png`; (4) `architecture-reference.py` (`4,240` B, `13:43:09`) -> `d:\pipelineguard\dashboard\design\reference\architecture-reference.py`. Existing untouched docs verified at: (5) `d:\pipelineguard\DESIGN.md` (`55,647` B, `2026-11-26 10:17:09`; older copy in Downloads `55,603` B `2026-11-25 19:00:58`), (6) `d:\pipelineguard\GATEHOUSE_3D_LAYER_SPEC.md` (`38,846` B, `2026-11-26 10:14:27`; matching copy in Downloads), (7) `d:\pipelineguard\dashboard\docs\BUILD_TRACKER.md`. |
| 3D spec §4.5 imports `../../styles/motion` and `heroScanStore` | Inspected `dashboard/src/` file tree | Actual motion helper lives at `dashboard/src/motion/motion.ts`; 3D stores will live under `dashboard/src/three/state/`. |
| Rule engine export symbols for UI & 3D | Verified `src/rules/{analyzer,registry,sampleWorkflows,severity}.ts` & ran `verifyRules.ts` | Exports `analyzeWorkflowText`, `calculateRisk`, `WORKFLOW_RULES` (24 entries: 23 active + `PG-WF-900`), `lookupRule`, `HERO_BROKEN_WORKFLOW`, `HERO_FIXED_WORKFLOW`, `PLAYGROUND_SAMPLES`, `SECRET_PATTERN_RULES`, `SEVERITY_META`. |
| React & Three.js peer dependency compatibility | Ran `npm ls react` and `npm view` for 3D packages | Installed `react@19.3.0`; `three@0.187.0`, `@react-three/fiber@9.8.2` (`react >=19 <19.4`), `@react-three/drei@10.7.9` (`react ^19`) are mutually compatible. |
| `@google/design.md` CLI lint invocation | Inspected npm cache `package.json` (`bin`) and ran `npx` variants | Package `@google/design.md@0.4.0` defines bin names `design.md` and `designmd`. Bare `npx @google/design.md lint ...` exits `1` on Windows/npx; `npx --yes --package=@google/design.md designmd lint DESIGN.md` runs clean (`exit 0`, `0 errors`). |
| Test / headless browser runners (`vitest`, Playwright) | Checked `npm ls` and browser paths | `vitest` and `playwright` are not yet in `dashboard/package.json`; local Chrome, Edge, and `%LOCALAPPDATA%\ms-playwright` are present on host. |
| Dashboard Step 0 reference search (`GATEHOUSE_DASHBOARD_REDESIGN.md`, `overview-reference-{light,dark}.png`, `overview-reference.py`, `.svg` variants) | Recursive case-insensitive scan across `d:\pipelineguard`, `Downloads`, `Desktop`, plus `Downloads\files (1).zip` inspection | Found newest copies at repo root (`2026-11-27 15:15:54`): (1) `d:\pipelineguard\GATEHOUSE_DASHBOARD_REDESIGN.md` (`7,394` B, `BFAE3AAA1B44`) -> `dashboard/design/GATEHOUSE_DASHBOARD_REDESIGN.md`; (2) `d:\pipelineguard\overview-reference-light.png` (`140,437` B, `9061E5AB62D2`) -> `dashboard/design/reference/overview-reference-light.png`; (3) `d:\pipelineguard\overview-reference-dark.png` (`143,726` B, `F1A93651E47B`) -> `dashboard/design/reference/overview-reference-dark.png`; (4) `d:\pipelineguard\overview-reference.py` (`8,700` B, `AFCFC5C02072`) -> `dashboard/design/reference/overview-reference.py`. The `.svg` variants (`overview-reference-light.svg`, `overview-reference-dark.svg`) were intentionally omitted per user instruction (Option 2); running `overview-reference.py` regenerates them if ever needed. |

## 4. Decisions

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-11-26 | Use repo-root `DESIGN.md` and `GATEHOUSE_3D_LAYER_SPEC.md` in place without duplicating files under `dashboard/design/`. | Avoid duplicate drifting specs; paths verified on disk. |
| 2026-11-26 | Use `npx --yes --package=@google/design.md designmd lint DESIGN.md` (and verify bare `@google/design.md` output remains unchanged) to run the v0.4.0 Design linter cleanly. | Verified package bin mapping (`designmd`) avoids npx bin-name mismatch on Windows. |
| 2026-11-26 | Classify Phase A findings A1–A14 strictly against `DESIGN.md` and hard constraints so Phase B touches only genuine `DESIGN.md` / correctness gaps before 3D Phase 0. | Matches requested three-stage execution order (A -> B -> 3D 0..7). |
| 2026-11-26 | Copy `@fontsource/instrument-sans` & `@fontsource/jetbrains-mono` Latin `.woff2` subsets into `dashboard/public/fonts/` and preload weights 400 & 600 cleanly via `/fonts/...`. | Ensures 100% offline deterministic font delivery with zero external Google Fonts dependency and matching preload URLs (<35 kB for 400+600). |
| 2026-11-26 | Keep `eslint.config.js` scoped to JS/JSX rather than forcing `--legacy-peer-deps` on `typescript-eslint@8.74.0` against `typescript@7.0.2`. | Clean npm resolution and native TypeScript 7 validation via `npx tsc --noEmit`. |
| 2026-11-27 | Kill `HeroGateScene`, `RuleCatalog3D`, `LedgerArtifactScene3D`, and CSS tilted preview layers (`R1`); rebuild `ArchitectureFlow3D` (`R2`) and `GateSequence3D` + `AttackPath3D` (`R3`) as `src/iso/` isometric SVGs; skip optional 2D rules bar strip. | Every deleted scene failed >=3 of the 7 rubric criteria; skipping the 2D rules strip avoids duplicating the table severity column; rebuilding `HowItWorks` and `AttackPath` in `src/iso/` gives both themes crisp `>=3:1` outlines and `>=12px` card labels. |

## 5. Blockers and Next Action

- **Blockers:** None.
- **Next action:** Complete — Dashboard Redesign phases `D0` through `D5` (plus Step 0) passed all automated build, unit, rule-engine, `DESIGN.md` lint, and Section 5 Playwright verification gates (`DASHBOARD_GATES_OK`).
