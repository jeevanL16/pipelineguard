# PipelineGuard Dashboard

The Vite application serves the public workflow playground at `/` and the operator console at `/app`. The console has routes for overview, findings, incidents, workflows, secrets, artifacts, pipelines, runs, audit, and settings. Vite proxies `/api` to FastAPI on port 8000 during development and preview.

## Run locally

From `backend/`, copy `.env.example` to `.env` for a new setup and install the Python requirements. The example enables loopback access for local development. Set `PIPELINEGUARD_LOOPBACK_ACCESS=true` in an existing development configuration if you want to use the dashboard before provisioning an operator.

```powershell
python -m pip install -r requirements.txt
python seed.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header --no-access-log
```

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

The design tokens are in `src/styles/tokens.css` and shared surfaces are in `src/styles/surfaces.css`. The isometric scenes use inline SVG and provide flat views for reading the same content. Set `--pg-radar-period` in the token file to change the 32-second sweep. The sweep pauses outside the viewport and in hidden tabs. Reduced-motion users see the static view.

See the [repository README](../README.md#production-configuration) for HTTPS hosting and operator setup.
