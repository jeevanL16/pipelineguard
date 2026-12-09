"""Additive migration 001: create/drop jit_role_grants table cleanly."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

JIT_GRANTS_TABLE_NAME = "jit_role_grants"


def build_jit_grants_table(metadata: MetaData) -> Table:
    """Define the additive jit_role_grants table."""
    return Table(
        JIT_GRANTS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("grant_id", String(64), unique=True, nullable=False),
        Column("actor", String(120), index=True, nullable=False),
        Column("base_role", String(20), nullable=False),
        Column("target_role", String(20), nullable=False),
        Column("reason", Text, nullable=False),
        Column("approved_by", String(120), nullable=False),
        Column("granted_at", BigInteger, nullable=False),
        Column("expires_at", BigInteger, index=True, nullable=False),
        Column("revoked_at", BigInteger, nullable=True),
        Column("revoked_by", String(120), nullable=True),
        Column("revoke_reason", Text, nullable=True),
    )


def upgrade(engine: Engine) -> None:
    """Create jit_role_grants table if missing."""
    metadata = MetaData()
    build_jit_grants_table(metadata).create(bind=engine, checkfirst=True)


def downgrade(engine: Engine) -> None:
    """Drop jit_role_grants table cleanly."""
    metadata = MetaData()
    build_jit_grants_table(metadata).drop(bind=engine, checkfirst=True)
