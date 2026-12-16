import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from app.auth import Bearer, DashboardUser, Database, operator_token_is_valid
from app.config import get_settings
from app.models.pipeline import Pipeline
from app.models.pipeline_run import PipelineRun
from app.routes._filters import apply_demo_filter
from app.schemas.pipeline_run import (
    PipelineRunCreate,
    PipelineRunResponse,
)
from app.schemas.validation import Identifier, IdentifierPath

router = APIRouter(prefix="/api/runs", tags=["Pipeline Runs"])
logger = logging.getLogger("pipelineguard.audit")


def _serialize_run(
    run: PipelineRun,
    *,
    has_operator_access: bool,
) -> PipelineRunResponse:
    """Serialize a PipelineRun while hiding branch names from unauthenticated callers."""
    return PipelineRunResponse.model_validate(run).model_copy(
        update={"branch": run.branch if has_operator_access else None}
    )


@router.get("", response_model=list[PipelineRunResponse])
def list_runs(
    response: Response,
    credentials: Bearer,
    db: Database,
    pipeline_id: Annotated[Identifier | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    settings = get_settings()
    query = apply_demo_filter(db.query(PipelineRun), PipelineRun, settings)
    if pipeline_id is not None:
        query = query.join(Pipeline, PipelineRun.pipeline_id == Pipeline.id)
        query = apply_demo_filter(query, Pipeline, settings)
        query = query.filter(Pipeline.pipeline_id == pipeline_id)
    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    runs = (
        query.order_by(PipelineRun.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    has_operator_access = bool(credentials and operator_token_is_valid(credentials.credentials))
    return [_serialize_run(run, has_operator_access=has_operator_access) for run in runs]


@router.post(
    "",
    response_model=PipelineRunResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_run(
    run_data: PipelineRunCreate,
    _user: DashboardUser,
    db: Database,
):
    pipeline = (
        db.query(Pipeline)
        .filter(Pipeline.id == run_data.pipeline_id)
        .first()
    )

    if pipeline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pipeline not found",
        )

    existing = (
        db.query(PipelineRun)
        .filter(PipelineRun.run_id == run_data.run_id)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A run with this run_id already exists",
        )

    run = PipelineRun(**run_data.model_dump())
    db.add(run)

    try:
        db.commit()
        db.refresh(run)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Run could not be recorded") from None
    except Exception:
        db.rollback()
        raise

    logger.info("pipeline_run_recorded")
    return _serialize_run(run, has_operator_access=True)


@router.get("/{run_id}", response_model=PipelineRunResponse)
def get_run(
    run_id: IdentifierPath,
    credentials: Bearer,
    db: Database,
):
    run = (
        apply_demo_filter(db.query(PipelineRun), PipelineRun, get_settings())
        .filter(PipelineRun.run_id == run_id)
        .first()
    )

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pipeline run not found",
        )

    has_operator_access = bool(credentials and operator_token_is_valid(credentials.credentials))
    return _serialize_run(run, has_operator_access=has_operator_access)
