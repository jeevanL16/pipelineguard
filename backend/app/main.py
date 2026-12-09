import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import Base, engine
from app.http_security import SecurityMiddleware
from app.routes.audit_logs import router as audit_logs_router
from app.routes.auth_routes import router as auth_router
from app.routes.pipeline_runs import router as pipeline_runs_router
from app.routes.pipelines import router as pipelines_router
from app.routes.security_events import router as security_events_router
from app.services.notifications import register_notification_hooks

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    audit = logging.getLogger("pipelineguard.audit")
    audit.setLevel(logging.INFO)
    if not audit.hasHandlers():
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        audit.addHandler(handler)
    Base.metadata.create_all(bind=engine)
    register_notification_hooks()
    yield


async def invalid_request(_request: Request, _error: RequestValidationError):
    return JSONResponse({"detail": "Invalid request data"}, status_code=422)


def security_contact():
    return FileResponse(DASHBOARD / "public" / ".well-known" / "security.txt", media_type="text/plain")


def health_check():
    return {"status": "healthy", "service": "pipelineguard-api"}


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


def _mount_access_control(app: FastAPI, settings) -> None:
    """Mount Phase C AccessControlMiddleware only when settings.access_enabled is True."""
    import secrets as _secrets
    import sys

    import jwt

    repo_root = str(Path(__file__).resolve().parents[2])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from security.access.config import AccessPolicyConfig, load_access_policy_file
    from security.access.middleware import AccessControlMiddleware
    from security.access.models import AccessPrincipal, Role
    from security.access.rbac import AccessEvaluator

    cfg = (
        load_access_policy_file(settings.access_policy_path)
        if settings.access_policy_path
        else AccessPolicyConfig(enabled=True)
    )
    evaluator = AccessEvaluator(cfg)

    def _extract_backend_principal(headers) -> AccessPrincipal | None:
        auth_header = headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            bound = evaluator.resolve_bearer_token(token)
            if bound is not None:
                return bound
            expected_scanner = settings.scanner_api_token.encode()
            if expected_scanner and _secrets.compare_digest(token.encode(), expected_scanner):
                return AccessPrincipal(
                    actor="scanner",
                    base_role=cfg.legacy_scanner_role,
                    auth_source="backend_scanner_token",
                )
            if len(settings.jwt_secret.encode()) >= 32:
                try:
                    payload = jwt.decode(
                        token,
                        settings.jwt_secret,
                        algorithms=["HS256"],
                        options={"require": ["sub", "exp", "iat", "role"]},
                    )
                    if payload.get("sub") == settings.dashboard_username:
                        return AccessPrincipal(
                            actor=str(payload["sub"]),
                            base_role=cfg.legacy_operator_role,
                            auth_source="backend_jwt",
                        )
                except jwt.InvalidTokenError:
                    return None
        explicit_role = headers.get("x-pipelineguard-role", "").strip().lower()
        if not settings.production and explicit_role:
            try:
                return AccessPrincipal(
                    actor=headers.get("x-pipelineguard-actor", "local-user"),
                    base_role=Role(explicit_role),
                    auth_source="dev_header",
                )
            except ValueError:
                return None
        return None

    app.add_middleware(
        AccessControlMiddleware,
        config=cfg,
        evaluator=evaluator,
        principal_extractor=_extract_backend_principal,
    )


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="PipelineGuard API",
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
        _mount_access_control(app, settings)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.include_router(pipelines_router)
    app.include_router(pipeline_runs_router)
    app.include_router(security_events_router)
    app.include_router(audit_logs_router)
    app.include_router(auth_router)
    app.get("/.well-known/security.txt", include_in_schema=False)(security_contact)
    app.get("/api/health")(health_check)
    app.get("/api/test")(test_connection)
    if settings.serve_dashboard:
        mount_dashboard(app)
    else:
        app.get("/")(root)
    return app


app = create_app()
