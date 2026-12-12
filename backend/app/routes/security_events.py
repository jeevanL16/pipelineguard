import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.auth import DashboardUser, Database, ScannerClient
from app.config import get_settings
from app.integrations import sanitize_code_snippet, scan_and_redact_ingest_log
from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.routes._filters import apply_demo_filter
from app.schemas.security_event import (
    SecurityEventCreate,
    SecurityEventResponse,
    SecurityEventStatusUpdate,
)
from app.schemas.validation import Identifier, IdentifierPath

router = APIRouter(prefix="/api/events", tags=["Security Events"])
logger = logging.getLogger("pipelineguard.audit")


@router.get("", response_model=list[SecurityEventResponse])
def list_events(
    response: Response,
    _user: DashboardUser,
    db: Database,
    pipeline_id: Annotated[Identifier | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = apply_demo_filter(db.query(SecurityEvent), SecurityEvent, get_settings())
    if pipeline_id is not None:
        query = query.filter(SecurityEvent.pipeline_id == pipeline_id)
    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    return (
        query.order_by(SecurityEvent.id.desc())
        .offset(offset)
        .limit(limit)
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

    payload = event_data.model_dump(exclude={"log_text"})
    if payload.get("code_snippet") is not None:
        payload["code_snippet"] = sanitize_code_snippet(payload["code_snippet"])

    if event_data.log_text is not None and get_settings().ingest_scan_enabled:
        secret_count, redacted_desc = scan_and_redact_ingest_log(
            event_data.log_text,
            str(payload["description"]),
        )
        payload["description"] = redacted_desc
        if secret_count > 0:
            suffix = f" [ingest_scan: {secret_count} secret(s) detected and redacted]"
            if len(payload["description"]) + len(suffix) <= 4000:
                payload["description"] = payload["description"] + suffix

    event = SecurityEvent(**payload)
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
        apply_demo_filter(db.query(SecurityEvent), SecurityEvent, get_settings())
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
        is_demo=bool(event.is_demo),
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
