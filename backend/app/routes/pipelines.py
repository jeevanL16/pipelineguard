import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError

from app.auth import (
    Bearer,
    DashboardUser,
    Database,
    PublicRequest,
    get_client_ip,
    operator_token_is_valid,
)
from app.config import get_settings
from app.integrations import close_request_db, open_request_db
from app.models.audit_log import AuditLog
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.models.security_event import SecurityEvent
from app.routes._filters import apply_demo_filter
from app.schemas.pipeline import (
    PipelineCreate,
    PipelineResponse,
    ScanAllResponse,
    ScanConfigStatusResponse,
)
from app.schemas.validation import IdentifierPath
from app.services.github_client import (
    GitHubClientError,
    get_github_token,
    normalize_repository_url,
    parse_github_repo_url,
    verify_public_github_repository,
)
from app.services.repo_scanner import (
    enforce_batch_scan_rate_limit,
    enforce_pipeline_cooldown,
    enforce_public_connect_rate_limit,
    enforce_scan_concurrency_limit,
    enforce_scan_rate_limit,
    execute_pipeline_scan_task,
    execute_scan_all_pipelines_task,
    get_scan_transport_for_tests,
    is_pipeline_scan_inflight,
)
from security.secrets.protection.redact import redact_secret_text

router = APIRouter(prefix="/api/pipelines", tags=["Pipelines"])
logger = logging.getLogger("pipelineguard.audit")


def _serialize_pipeline(
    pipeline: Pipeline,
    *,
    has_operator_access: bool,
) -> PipelineResponse:
    """Serialize a Pipeline with scan-error secret redaction."""
    return PipelineResponse.model_validate(pipeline).model_copy(
        update={
            "repository": pipeline.repository,
            "branch": pipeline.branch,
            "last_scan_error": (
                redact_secret_text(pipeline.last_scan_error)
                if pipeline.last_scan_error else None
            ),
        }
    )


def _find_duplicate_repo_branch(
    db: Database,
    *,
    repository: str | None,
    branch: str | None,
) -> Pipeline | None:
    norm_repo = normalize_repository_url(repository)
    if not norm_repo:
        return None
    eff_branch = (branch or "main").strip()
    candidates = (
        apply_demo_filter(db.query(Pipeline), Pipeline, get_settings())
        .filter(Pipeline.repository.isnot(None))
        .all()
    )
    for existing in candidates:
        existing_norm = normalize_repository_url(existing.repository)
        existing_branch = (existing.branch or "main").strip()
        if existing_norm == norm_repo and existing_branch == eff_branch:
            return existing
    return None


@router.get("", response_model=list[PipelineResponse])
def list_pipelines(
    response: Response,
    credentials: Bearer,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    settings = get_settings()
    query = apply_demo_filter(db.query(Pipeline), Pipeline, settings)
    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    pipelines = (
        query.order_by(Pipeline.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    has_operator_access = bool(credentials and operator_token_is_valid(credentials.credentials))
    return [
        _serialize_pipeline(pipeline, has_operator_access=has_operator_access)
        for pipeline in pipelines
    ]


@router.post(
    "",
    response_model=PipelineResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pipeline(
    pipeline_data: PipelineCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: PublicRequest,
    db: Database,
):
    settings = get_settings()
    is_operator = bool(user.get("is_operator"))
    if not is_operator:
        enforce_public_connect_rate_limit(f"ip:{get_client_ip(request)}", settings)

    existing = (
        db.query(Pipeline)
        .filter(Pipeline.pipeline_id == pipeline_data.pipeline_id)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pipeline with this pipeline_id already exists",
        )

    dup = _find_duplicate_repo_branch(
        db,
        repository=pipeline_data.repository,
        branch=pipeline_data.branch,
    )
    if dup is not None:
        eff_branch = (pipeline_data.branch or "main").strip()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Repository '{pipeline_data.repository}' on branch '{eff_branch}' "
                f"is already connected as '{dup.pipeline_id}'."
            ),
        )

    parsed_repo = parse_github_repo_url(pipeline_data.repository, settings)
    if not is_operator:
        if parsed_repo is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Public users may only connect allowlisted public GitHub repositories (https://github.com/owner/repo)",
            )
        owner, repo = parsed_repo
        try:
            verify_public_github_repository(
                owner,
                repo,
                settings,
                transport_override=get_scan_transport_for_tests(),
            )
        except GitHubClientError as exc:
            headers = {"Retry-After": "60"} if exc.status_code == 429 else None
            raise HTTPException(status_code=exc.status_code, detail=exc.message, headers=headers) from exc

    can_scan = settings.scan_on_connect and parsed_repo is not None
    if can_scan:
        enforce_scan_concurrency_limit(settings)

    pipeline = Pipeline(
        **pipeline_data.model_dump(),
        is_demo=False,
        last_scan_status="queued" if can_scan else "never",
    )
    db.add(pipeline)

    try:
        db.commit()
        db.refresh(pipeline)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Pipeline could not be registered") from None
    except Exception:
        db.rollback()
        raise

    if can_scan:
        app_ref = request.app
        background_tasks.add_task(
            execute_pipeline_scan_task,
            lambda: open_request_db(app_ref),
            close_request_db,
            pipeline.pipeline_id,
        )

    logger.info("pipeline_registered")
    return _serialize_pipeline(pipeline, has_operator_access=True)


@router.get("/scan-config", response_model=ScanConfigStatusResponse)
def get_scan_config_status(
    db: Database,
):
    settings = get_settings()
    rows = apply_demo_filter(db.query(Pipeline), Pipeline, settings).all()
    unscanned = sum(
        1
        for p in rows
        if p.repository
        and parse_github_repo_url(str(p.repository), settings) is not None
        and (p.last_scan_status is None or str(p.last_scan_status).lower() == "never")
    )
    return ScanConfigStatusResponse(
        github_token_configured=bool(get_github_token(settings)),
        token_env_var=settings.github_proxy_token_env or "GITHUB_TOKEN",
        unauthenticated_limit_per_hour=60,
        unscanned_count=unscanned,
    )


@router.post(
    "/scan-all",
    response_model=ScanAllResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_scan_all_pipelines(
    request: Request,
    background_tasks: BackgroundTasks,
    user: DashboardUser,
    db: Database,
):
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    enforce_batch_scan_rate_limit(f"{user.get('username', 'op')}:{client_ip}", settings)

    rows = (
        apply_demo_filter(db.query(Pipeline), Pipeline, settings)
        .order_by(Pipeline.id.asc())
        .all()
    )
    unscanned_first = sorted(
        rows,
        key=lambda p: (0 if (p.last_scan_status is None or p.last_scan_status == "never") else 1, p.id),
    )

    queued_ids: list[str] = []
    skipped_count = 0
    for pipe in unscanned_first:
        cur_status = str(pipe.last_scan_status or "never").lower()
        if not pipe.repository or parse_github_repo_url(str(pipe.repository), settings) is None:
            skipped_count += 1
            continue
        if cur_status in {"queued", "running"} or is_pipeline_scan_inflight(str(pipe.pipeline_id)):
            skipped_count += 1
            continue
        pipe.last_scan_status = "queued"
        pipe.last_scan_error = None
        queued_ids.append(str(pipe.pipeline_id))

    if queued_ids:
        db.commit()
        app_ref = request.app
        background_tasks.add_task(
            execute_scan_all_pipelines_task,
            lambda: open_request_db(app_ref),
            close_request_db,
            queued_ids,
        )
        logger.info("pipeline_scan_all_queued", extra={"count": len(queued_ids)})

    has_token = bool(get_github_token(settings))
    if not queued_ids:
        msg = "No eligible idle GitHub pipelines available to scan."
    elif has_token:
        msg = f"Queued sequential scan for {len(queued_ids)} pipeline(s)."
    else:
        msg = (
            f"Queued sequential scan for {len(queued_ids)} pipeline(s) without GITHUB_TOKEN "
            "(60 req/hr unauthenticated GitHub limit applies)."
        )

    return ScanAllResponse(
        queued_count=len(queued_ids),
        skipped_count=skipped_count,
        queued_pipeline_ids=queued_ids,
        github_token_configured=has_token,
        message=msg,
    )


@router.get("/{pipeline_id}", response_model=PipelineResponse)
def get_pipeline(
    pipeline_id: IdentifierPath,
    credentials: Bearer,
    db: Database,
):
    pipeline = (
        apply_demo_filter(db.query(Pipeline), Pipeline, get_settings())
        .filter(Pipeline.pipeline_id == pipeline_id)
        .first()
    )

    if pipeline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pipeline not found",
        )

    has_operator_access = bool(credentials and operator_token_is_valid(credentials.credentials))
    return _serialize_pipeline(pipeline, has_operator_access=has_operator_access)


@router.post(
    "/{pipeline_id}/scan",
    response_model=PipelineResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_pipeline_scan(
    pipeline_id: IdentifierPath,
    request: Request,
    background_tasks: BackgroundTasks,
    user: PublicRequest,
    db: Database,
):
    settings = get_settings()
    client_ip = get_client_ip(request)
    enforce_scan_rate_limit(f"ip:{client_ip}", settings)

    pipeline = (
        apply_demo_filter(db.query(Pipeline), Pipeline, settings)
        .filter(Pipeline.pipeline_id == pipeline_id)
        .first()
    )
    if pipeline is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")

    if not pipeline.repository or parse_github_repo_url(pipeline.repository, settings) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pipeline does not reference an allowlisted GitHub repository URL",
        )

    cur_status = str(pipeline.last_scan_status or "never").lower()
    if cur_status in {"queued", "running"} or is_pipeline_scan_inflight(str(pipeline.pipeline_id)):
        logger.info("pipeline_scan_already_active")
        return _serialize_pipeline(pipeline, has_operator_access=bool(user.get("is_operator")))

    enforce_scan_concurrency_limit(settings)
    if not user.get("is_operator"):
        enforce_pipeline_cooldown(str(pipeline.pipeline_id), settings)

    pipeline.last_scan_status = "queued"
    pipeline.last_scan_error = None
    db.commit()
    db.refresh(pipeline)

    app_ref = request.app
    background_tasks.add_task(
        execute_pipeline_scan_task,
        lambda: open_request_db(app_ref),
        close_request_db,
        pipeline.pipeline_id,
    )
    logger.info("pipeline_scan_queued")
    return _serialize_pipeline(pipeline, has_operator_access=True)


@router.delete("/{pipeline_id}")
def delete_pipeline(
    pipeline_id: IdentifierPath,
    _user: DashboardUser,
    db: Database,
):
    settings = get_settings()
    pipeline = (
        apply_demo_filter(db.query(Pipeline), Pipeline, settings)
        .filter(Pipeline.pipeline_id == pipeline_id)
        .first()
    )
    if pipeline is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")

    event_ids = [
        row[0]
        for row in db.query(SecurityEvent.event_id)
        .filter(SecurityEvent.pipeline_id == pipeline.pipeline_id)
        .all()
    ]
    try:
        if event_ids:
            db.query(AuditLog).filter(AuditLog.event_id.in_(event_ids)).delete(
                synchronize_session=False
            )
            db.query(SecurityEvent).filter(SecurityEvent.pipeline_id == pipeline.pipeline_id).delete(
                synchronize_session=False
            )
        db.query(PipelineRun).filter(PipelineRun.pipeline_id == pipeline.id).delete(
            synchronize_session=False
        )
        db.delete(pipeline)
        db.commit()
    except Exception:
        db.rollback()
        raise

    logger.info("pipeline_deleted")
    return {"deleted": pipeline_id}
