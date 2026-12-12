import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import engine, get_db
from app.http_security import SecurityMiddleware
from app.integrations import (
    close_request_db,
    ensure_g1_schema_preflight,
    mount_access_control,
    open_request_db,
)
from app.observability import configure_structured_logging, register_observability
from app.routes.audit_logs import router as audit_logs_router
from app.routes.auth_routes import router as auth_router
from app.routes.github_proxy import router as github_proxy_router
from app.routes.pipeline_runs import router as pipeline_runs_router
from app.routes.pipelines import router as pipelines_router
from app.routes.security_events import router as security_events_router
from app.services.notifications import register_notification_hooks
from app.services.repo_scanner import recover_stale_pipeline_scans

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def read_app_version() -> str:
    try:
        text = PYPROJECT.read_text(encoding="utf-8")
    except OSError:
        return "1.0.0"
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    return match.group(1) if match else "1.0.0"


APP_VERSION = read_app_version()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    audit = logging.getLogger("pipelineguard.audit")
    audit.setLevel(logging.INFO)
    if not audit.hasHandlers():
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        audit.addHandler(handler)
    ensure_g1_schema_preflight(engine)
    if get_db in _app.dependency_overrides:
        db, gen = open_request_db(_app)
        try:
            recover_stale_pipeline_scans(db)
        finally:
            close_request_db(db, gen)
    else:
        with Session(engine) as db:
            recover_stale_pipeline_scans(db)
    register_notification_hooks()
    yield


async def invalid_request(_request: Request, _error: RequestValidationError):
    return JSONResponse({"detail": "Invalid request data"}, status_code=422)


def security_contact():
    return FileResponse(DASHBOARD / "public" / ".well-known" / "security.txt", media_type="text/plain")


def health_check():
    return {"status": "healthy", "service": "pipelineguard-api", "version": APP_VERSION}


def test_connection():
    return {"message": "React and FastAPI connection successful", "backend": "PipelineGuard API"}


def root():
    return {"project": "PipelineGuard", "status": "running"}


def mount_dashboard(app: FastAPI) -> None:
    dist = DASHBOARD / "dist"
    index = (dist / "index.html").read_text(encoding="utf-8")
    private_index = index.replace("<head>", '<head><meta name="robots" content="noindex, nofollow">', 1)
    for directory in ("assets", "fonts", "images"):
        app.mount(f"/{directory}", StaticFiles(directory=dist / directory), name=directory)

    @app.get("/", include_in_schema=False)
    def landing():
        return HTMLResponse(index)

    @app.get("/app", include_in_schema=False)
    @app.get("/app/{section:path}", include_in_schema=False)
    def console(section: str = ""):
        return HTMLResponse(private_index)

    @app.get("/{asset}", include_in_schema=False)
    def dashboard_asset(asset: str):
        if asset not in {"favicon.svg", "favicon-critical.svg", "icons.svg", "theme-init.js"}:
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(dist / asset)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_structured_logging(settings.json_logging_enabled)
    app = FastAPI(
        title="PipelineGuard API",
        version=APP_VERSION,
        debug=False,
        lifespan=lifespan,
        docs_url=None if settings.production else "/docs",
        redoc_url=None if settings.production else "/redoc",
        openapi_url=None if settings.production else "/openapi.json",
        redirect_slashes=False,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts), www_redirect=False)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "X-PipelineGuard-CSRF"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(SecurityMiddleware, settings=settings)
    if settings.access_enabled:
        mount_access_control(app, settings)
    register_observability(app, settings)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.include_router(pipelines_router)
    app.include_router(pipeline_runs_router)
    app.include_router(security_events_router)
    app.include_router(audit_logs_router)
    app.include_router(auth_router)
    app.include_router(github_proxy_router)
    app.get("/.well-known/security.txt", include_in_schema=False)(security_contact)
    app.get("/api/health")(health_check)
    app.get("/api/test")(test_connection)
    if settings.serve_dashboard:
        mount_dashboard(app)
    else:
        app.get("/")(root)
    return app


app = create_app()
