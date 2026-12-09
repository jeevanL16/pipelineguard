"""Additive migration 002: create/drop encrypted MFA enrollment and replay-guard tables."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

MFA_ENROLLMENTS_TABLE_NAME = "mfa_enrollments"
MFA_USED_TOKENS_TABLE_NAME = "mfa_used_tokens"


def build_mfa_tables(metadata: MetaData) -> tuple[Table, Table]:
    """Define mfa_enrollments and mfa_used_tokens SQLAlchemy Core tables."""
    enrollments = Table(
        MFA_ENROLLMENTS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("actor", String(120), unique=True, nullable=False),
        Column("encrypted_secret", Text, nullable=False),
        Column("recovery_code_hashes", Text, nullable=False),
        Column("enabled", Boolean, nullable=False, default=True),
        Column("created_at", BigInteger, nullable=False),
    )
    used_tokens = Table(
        MFA_USED_TOKENS_TABLE_NAME,
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("actor", String(120), index=True, nullable=False),
        Column("step_digest", String(64), nullable=False),
        Column("used_at", BigInteger, nullable=False),
        UniqueConstraint("actor", "step_digest", name="uq_mfa_actor_step_digest"),
    )
    return enrollments, used_tokens


def upgrade(engine: Engine) -> None:
    """Create MFA tables if missing."""
    metadata = MetaData()
    build_mfa_tables(metadata)
    metadata.create_all(bind=engine, checkfirst=True)


def downgrade(engine: Engine) -> None:
    """Drop MFA tables cleanly."""
    metadata = MetaData()
    enrollments, used_tokens = build_mfa_tables(metadata)
    used_tokens.drop(bind=engine, checkfirst=True)
    enrollments.drop(bind=engine, checkfirst=True)
