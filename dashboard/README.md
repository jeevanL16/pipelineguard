# PipelineGuard Dashboard

The Vite application serves the public workflow playground at `/` and the operator console at `/app`. The console has routes for overview, findings, incidents, workflows, secrets, artifacts, pipelines, runs, audit, and settings. Vite proxies `/api` to FastAPI on port 8000 during development and preview.

## Run locally

From `backend/`, copy `.env.example` to `.env` for a new setup and install the Python requirements. The example enables loopback access for local development. Set `PIPELINEGUARD_LOOPBACK_ACCESS=true` in an existing development configuration if you want to use the dashboard before provisioning an operator.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header --no-access-log
```

Optional sample demo records require setting `PIPELINEGUARD_DEMO_MODE=true` before running `python seed.py`. By default, demo records are hidden and newly connected repositories trigger real in-memory workflow and secret scans.

In another terminal, from `dashboard/`:

```powershell
npm ci
npm run dev
```

Open [the landing page](http://127.0.0.1:5173/) or [the console](http://127.0.0.1:5173/app). The sample YAML and artifact verifier run in the browser. The console reads live API data.

## Build and verify

```powershell
npm run lint
npx tsc --noEmit
npm test
npm run build
```

From the repository root, run the Python suites in the same environment that has the backend and test dependencies:

```powershell
python -m pytest -q backend/tests --no-cov -o "pythonpath=backend ."
python -m pytest -q security/workflow/tests security/secrets/tests security/artifacts/tests --no-cov
```

The design tokens are in `src/styles/tokens.css`. Shared surfaces live in `src/styles/surfaces.css` and landing layouts in `src/styles/landing.css`. Inter and JetBrains Mono are self-hosted.

The flat diagrams use responsive inline SVG icons and HTML labels. Use `packetTravelMs` in `src/motion/motion.ts` to adjust the time between stages. Playback pauses while offscreen, hovered, focused, or in a hidden tab. Manual steps work with reduced motion.

After building, run `npm run audit:visual` from `dashboard/` to start a local API against a temporary database. The script captures all 11 routes at 360, 768, 1280, and 1920 px in both themes, and writes screenshots and the axe-core report to `audit/after/`. Use `npm run audit:visual -- --components-only` to run only the interaction tests. Use `npm run audit:visual -- --release-matrix` for the 32 release-review captures under `docs/ui-after/`. Set `PG_VISUAL_PYTHON` or `PG_CHROME_PATH` if the required runtime is installed at a nonstandard path.

Run `npm run audit:visual -- --motion` for both motion preferences across the release widths and for the keyboard interaction videos in `docs/ui-motion/`. The motion harness uses a disposable database with a mocked GitHub transport. Install Playwright ffmpeg for video capture.

See the [repository README](../README.md#production-configuration) for HTTPS hosting and operator setup.
