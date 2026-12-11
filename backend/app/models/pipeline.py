from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from app.database import Base


class Pipeline(Base):
    __tablename__ = "pipelines"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(String(100), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    repository = Column(String(500), nullable=True)
    branch = Column(String(255), nullable=True)
    status = Column(String(50), default="ACTIVE", nullable=False)
    is_demo = Column(Boolean, nullable=True, default=False)
    last_scan_at = Column(DateTime(timezone=True), nullable=True)
    last_scan_status = Column(String(30), nullable=True, default="never")
    last_scan_ref = Column(String(100), nullable=True)
    last_scan_error = Column(Text, nullable=True)
    last_scan_files = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
