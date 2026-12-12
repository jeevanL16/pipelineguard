from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from app.database import Base


class SecurityEvent(Base):
    __tablename__ = "security_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(100), unique=True, nullable=False, index=True)
    pipeline_id = Column(String(100), nullable=True, index=True)
    source = Column(String(100), nullable=False)
    event_type = Column(String(100), nullable=False)
    severity = Column(String(20), nullable=False)
    risk_score = Column(Integer, nullable=False, default=0)
    status = Column(String(30), nullable=False, default="OPEN", index=True)
    description = Column(Text, nullable=False)
    file_path = Column(String(500), nullable=True)
    line_number = Column(Integer, nullable=True)
    code_snippet = Column(Text, nullable=True)
    fingerprint = Column(String(128), nullable=True, index=True)
    commit_sha = Column(String(64), nullable=True)
    is_demo = Column(Boolean, nullable=True, default=False)
    timestamp = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
