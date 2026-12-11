from typing import Annotated

from fastapi import APIRouter, Query

from app.auth import DashboardUser, Database
from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.routes._filters import apply_demo_filter
from app.schemas.validation import Identifier

router = APIRouter(prefix="/api/audit-logs", tags=["Audit Logs"])


@router.get("")
def list_audit_logs(
    _user: DashboardUser,
    db: Database,
    pipeline_id: Annotated[Identifier | None, Query()] = None,
):
    settings = get_settings()
    query = apply_demo_filter(db.query(AuditLog), AuditLog, settings)
    if pipeline_id is not None:
        query = query.join(SecurityEvent, AuditLog.event_id == SecurityEvent.event_id)
        query = apply_demo_filter(query, SecurityEvent, settings)
        query = query.filter(SecurityEvent.pipeline_id == pipeline_id)
    records = (
        query.order_by(AuditLog.changed_at.desc(), AuditLog.id.desc())
        .limit(200)
        .all()
    )

    return [
        {
            "id": record.id,
            "event_id": record.event_id,
            "previous_status": record.previous_status,
            "new_status": record.new_status,
            "actor": record.actor,
            "reason": record.reason,
            "is_demo": bool(record.is_demo),
            "changed_at": record.changed_at,
        }
        for record in records
    ]
