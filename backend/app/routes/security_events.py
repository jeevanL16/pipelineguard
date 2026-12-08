import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.auth import DashboardUser, Database, ScannerClient
from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.schemas.security_event import (
    SecurityEventCreate,
    SecurityEventResponse,
    SecurityEventStatusUpdate,
)
from app.schemas.validation import IdentifierPath

router = APIRouter(prefix="/api/events", tags=["Security Events"])
logger = logging.getLogger("pipelineguard.audit")


@router.get("", response_model=list[SecurityEventResponse])
def list_events(
    _user: DashboardUser,
    db: Database,
):
    return (
        db.query(SecurityEvent)
        .order_by(SecurityEvent.id.desc())
        .all()
    )


@router.post(
    "",
    response_model=SecurityEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_event(
    event_data: SecurityEventCreate,
    client: ScannerClient,
    db: Database,
):
    existing = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.event_id == event_data.event_id)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An event with this event_id already exists",
        )

    event = SecurityEvent(**event_data.model_dump())
    db.add(event)

    try:
        db.commit()
        db.refresh(event)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Event could not be recorded") from None
    except Exception:
        db.rollback()
        raise

    logger.info("security_event_ingested")
    return event


@router.patch("/{event_id}/status", response_model=SecurityEventResponse)
def update_event_status(
    event_id: IdentifierPath,
    status_data: SecurityEventStatusUpdate,
    user: DashboardUser,
    db: Database,
):
    new_status = status_data.status

    event = (
        db.query(SecurityEvent)
        .filter(SecurityEvent.event_id == event_id)
        .first()
    )

    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Security event not found",
        )

    previous_status = event.status

    if previous_status == new_status:
        return event

    audit_log = AuditLog(
        event_id=event.event_id,
        previous_status=previous_status,
        new_status=new_status,
        actor=user["username"],
    )
    try:
        changed = db.execute(
            update(SecurityEvent)
            .where(SecurityEvent.event_id == event_id, SecurityEvent.status == previous_status)
            .values(status=new_status)
        )
        if changed.rowcount != 1:
            raise HTTPException(status_code=409, detail="Finding changed. Refresh and try again")
        db.add(audit_log)
        db.commit()
        db.refresh(event)
    except Exception:
        db.rollback()
        raise

    logger.info("security_event_status_changed")
    return event
