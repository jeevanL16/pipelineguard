"""Additive migration 003: create/drop access_audit_logs table cleanly."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    DateTime,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
)

ACCESS_AUDIT_LOGS_TABLE_NAME = "access_audit_logs"


def build_access_audit_logs_table(metadata: MetaData) -> Table:
    """Define the additive access_audit_logs SQLAlchemy Core table."""
    return Table(
        ACCESS_AUDIT_LOGS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("audit_id", String(64), unique=True, nullable=False),
        Column("actor", String(120), index=True, nullable=False),
        Column("operation", String(100), index=True, nullable=False),
        Column("base_role", String(20), nullable=True),
        Column("effective_role", String(20), nullable=True),
        Column("result", String(10), index=True, nullable=False),
        Column("http_status", Integer, nullable=False),
        Column("mfa_verified", Boolean, nullable=False, default=False),
        Column("jit_grant_id", String(64), nullable=True),
        Column("reason", Text, nullable=False),
        Column(
            "created_at",
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


def upgrade(engine: Engine | Connection) -> None:
    """Create access_audit_logs table if missing."""
    metadata = MetaData()
    build_access_audit_logs_table(metadata).create(bind=engine, checkfirst=True)


def downgrade(engine: Engine | Connection) -> None:
    """Drop access_audit_logs table cleanly."""
    metadata = MetaData()
    build_access_audit_logs_table(metadata).drop(bind=engine, checkfirst=True)
