import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.auth import DashboardUser, Database
from app.models.pipeline import Pipeline
from app.schemas.pipeline import PipelineCreate, PipelineResponse
from app.schemas.validation import IdentifierPath

router = APIRouter(prefix="/api/pipelines", tags=["Pipelines"])
logger = logging.getLogger("pipelineguard.audit")


@router.get("", response_model=list[PipelineResponse])
def list_pipelines(
    _user: DashboardUser,
    db: Database,
):
    return db.query(Pipeline).order_by(Pipeline.id.desc()).all()


@router.post(
    "",
    response_model=PipelineResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pipeline(
    pipeline_data: PipelineCreate,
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

    pipeline = Pipeline(**pipeline_data.model_dump())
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

    logger.info("pipeline_registered")
    return pipeline


@router.get("/{pipeline_id}", response_model=PipelineResponse)
def get_pipeline(
    pipeline_id: IdentifierPath,
    _user: DashboardUser,
    db: Database,
):
    pipeline = (
        db.query(Pipeline)
        .filter(Pipeline.pipeline_id == pipeline_id)
        .first()
    )

    if pipeline is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pipeline not found",
        )

    return pipeline
