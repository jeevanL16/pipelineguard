"""Additive migration 001: create/drop secret_rotation_logs table cleanly."""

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

ROTATION_LOGS_TABLE_NAME = "secret_rotation_logs"


def build_rotation_logs_table(metadata: MetaData) -> Table:
    """Define the additive secret_rotation_logs table."""
    return Table(
        ROTATION_LOGS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("rotation_id", String(64), unique=True, nullable=False),
        Column("idempotency_key", String(64), index=True, nullable=False),
        Column("event_id", String(100), index=True, nullable=False),
        Column("secret_ref", String(512), nullable=False),
        Column("backend", String(50), nullable=False),
        Column("action_mode", String(30), nullable=False),
        Column("outcome", String(30), nullable=False),
        Column("dry_run", Boolean, nullable=False),
        Column("rotated", Boolean, nullable=False, default=False),
        Column("revoked", Boolean, nullable=False, default=False),
        Column("message", Text, nullable=False),
        Column(
            "created_at",
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


def upgrade(engine: Engine | Connection) -> None:
    """Create secret_rotation_logs table if missing."""
    metadata = MetaData()
    build_rotation_logs_table(metadata).create(bind=engine, checkfirst=True)


def downgrade(engine: Engine | Connection) -> None:
    """Drop secret_rotation_logs table cleanly."""
    metadata = MetaData()
    build_rotation_logs_table(metadata).drop(bind=engine, checkfirst=True)
