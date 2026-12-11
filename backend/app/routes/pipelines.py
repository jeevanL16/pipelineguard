import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError

from app.auth import DashboardUser, Database
from app.config import get_settings
from app.integrations import close_request_db, open_request_db
from app.models.audit_log import AuditLog
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.models.security_event import SecurityEvent
from app.routes._filters import apply_demo_filter
from app.schemas.pipeline import PipelineCreate, PipelineResponse
from app.schemas.validation import IdentifierPath
from app.services.github_client import normalize_repository_url, parse_github_repo_url
from app.services.repo_scanner import enforce_scan_rate_limit, execute_pipeline_scan_task

router = APIRouter(prefix="/api/pipelines", tags=["Pipelines"])
logger = logging.getLogger("pipelineguard.audit")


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
    _user: DashboardUser,
    db: Database,
):
    settings = get_settings()
    return (
        apply_demo_filter(db.query(Pipeline), Pipeline, settings)
        .order_by(Pipeline.id.desc())
        .all()
    )


@router.post(
    "",
    response_model=PipelineResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pipeline(
    pipeline_data: PipelineCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    _user: DashboardUser,
    db: Database,
):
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

    settings = get_settings()
    can_scan = (
        settings.scan_on_connect
        and pipeline_data.repository is not None
        and parse_github_repo_url(pipeline_data.repository, settings) is not None
    )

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
    return pipeline


@router.get("/{pipeline_id}", response_model=PipelineResponse)
def get_pipeline(
    pipeline_id: IdentifierPath,
    _user: DashboardUser,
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

    return pipeline


@router.post(
    "/{pipeline_id}/scan",
    response_model=PipelineResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_pipeline_scan(
    pipeline_id: IdentifierPath,
    request: Request,
    background_tasks: BackgroundTasks,
    user: DashboardUser,
    db: Database,
):
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    enforce_scan_rate_limit(f"{user.get('username', 'op')}:{client_ip}", settings)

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
    return pipeline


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
