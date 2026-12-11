"""Additive migration 001: create/drop response_action_logs table without touching existing tables."""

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

RESPONSE_ACTION_LOGS_TABLE_NAME = "response_action_logs"


def build_response_action_logs_table(metadata: MetaData) -> Table:
    """Define the additive response_action_logs SQLAlchemy Core Table."""
    return Table(
        RESPONSE_ACTION_LOGS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("action_id", String(100), unique=True, nullable=False),
        Column("idempotency_key", String(64), index=True, nullable=False),
        Column("event_id", String(100), index=True, nullable=True),
        Column("pipeline_id", String(100), nullable=True),
        Column("repository", String(255), nullable=False),
        Column("severity", String(20), nullable=False),
        Column("action_kind", String(50), nullable=False),
        Column("provider", String(50), nullable=False),
        Column("outcome", String(30), nullable=False),
        Column("dry_run", Boolean, nullable=False),
        Column("http_status", Integer, nullable=True),
        Column("evidence_sha256", String(64), nullable=True),
        Column("evidence_path", String(500), nullable=True),
        Column("message", Text, nullable=False),
        Column(
            "created_at",
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


def upgrade(engine: Engine | Connection) -> None:
    """Create the additive response_action_logs table if missing."""
    metadata = MetaData()
    table = build_response_action_logs_table(metadata)
    table.create(bind=engine, checkfirst=True)


def downgrade(engine: Engine | Connection) -> None:
    """Drop the additive response_action_logs table cleanly."""
    metadata = MetaData()
    table = build_response_action_logs_table(metadata)
    table.drop(bind=engine, checkfirst=True)
