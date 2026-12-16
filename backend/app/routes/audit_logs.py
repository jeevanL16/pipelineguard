from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.auth import Bearer, DashboardUser, Database, operator_token_is_valid
from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.routes._filters import apply_demo_filter
from app.schemas.validation import Identifier
from security.secrets.protection.redact import redact_secret_text

router = APIRouter(prefix="/api/audit-logs", tags=["Audit Logs"])


@router.get("")
def list_audit_logs(
    response: Response,
    credentials: Bearer,
    db: Database,
    pipeline_id: Annotated[Identifier | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    settings = get_settings()
    query = apply_demo_filter(db.query(AuditLog), AuditLog, settings)
    if pipeline_id is not None:
        query = query.join(SecurityEvent, AuditLog.event_id == SecurityEvent.event_id)
        query = apply_demo_filter(query, SecurityEvent, settings)
        query = query.filter(SecurityEvent.pipeline_id == pipeline_id)
    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    records = (
        query.order_by(AuditLog.changed_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    has_operator_access = bool(credentials and operator_token_is_valid(credentials.credentials))
    return [
        {
            "id": record.id,
            "event_id": record.event_id,
            "previous_status": record.previous_status,
            "new_status": record.new_status,
            "actor": redact_secret_text(record.actor) if has_operator_access else "operator",
            "reason": redact_secret_text(record.reason) if has_operator_access and record.reason else None,
            "is_demo": bool(record.is_demo),
            "changed_at": record.changed_at,
        }
        for record in records
    ]
