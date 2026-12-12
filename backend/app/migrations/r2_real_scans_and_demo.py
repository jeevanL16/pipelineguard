"""Additive idempotent R1/R2/R4 columns, demo backfill, and purge-demo support.

Adds:
- ``pipelines.is_demo`` + scan state columns (``last_scan_at``, ``last_scan_status``,
  ``last_scan_ref``, ``last_scan_error``, ``last_scan_files``)
- ``pipeline_runs.is_demo``
- ``security_events.is_demo``, ``security_events.fingerprint``, ``security_events.commit_sha``
- ``audit_logs.is_demo``, ``audit_logs.reason``

Works on both SQLite and PostgreSQL by inspecting columns and indexes first.
Idempotently marks legacy ``seed.py`` rows as ``is_demo=True`` without deleting rows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import Engine, inspect, text

DEMO_PIPELINE_IDS: tuple[str, ...] = (
    "pipe-auth-service",
    "pipe-payments-api",
    "pipe-data-pipeline",
    "pipe-frontend-app",
)
DEMO_RUN_IDS: tuple[str, ...] = ("run-101", "run-102", "run-103", "run-104")
DEMO_EVENT_IDS: tuple[str, ...] = ("EVT-PG-001", "EVT-PG-002", "EVT-PG-003", "EVT-PG-004")

PIPELINES_R2_COLUMNS: tuple[tuple[str, str], ...] = (
    ("is_demo", "BOOLEAN"),
    ("last_scan_at", "DATETIME"),
    ("last_scan_status", "VARCHAR(30)"),
    ("last_scan_ref", "VARCHAR(100)"),
    ("last_scan_error", "TEXT"),
    ("last_scan_files", "INTEGER"),
)

PIPELINE_RUNS_R2_COLUMNS: tuple[tuple[str, str], ...] = (
    ("is_demo", "BOOLEAN"),
)

SECURITY_EVENTS_R2_COLUMNS: tuple[tuple[str, str], ...] = (
    ("is_demo", "BOOLEAN"),
    ("fingerprint", "VARCHAR(128)"),
    ("commit_sha", "VARCHAR(64)"),
)

AUDIT_LOGS_R2_COLUMNS: tuple[tuple[str, str], ...] = (
    ("is_demo", "BOOLEAN"),
    ("reason", "VARCHAR(500)"),
)

_PG_TYPE_MAP: dict[str, str] = {
    "DATETIME": "TIMESTAMPTZ",
}

_FINGERPRINT_INDEX = "ix_security_events_fingerprint"
_STATUS_INDEX = "ix_security_events_status"
_CREATED_AT_INDEX = "ix_security_events_created_at"
_SECURITY_EVENT_INDEXES: tuple[tuple[str, str], ...] = (
    (_FINGERPRINT_INDEX, "fingerprint"),
    (_STATUS_INDEX, "status"),
    (_CREATED_AT_INDEX, "created_at"),
)


@dataclass(frozen=True)
class R2MigrationStep:
    """Single planned or executed DDL/backfill step."""

    table: str
    column: str
    action: str
    sql: str
    applied: bool


def _existing_columns(engine: Engine, table_name: str) -> set[str]:
    inspector = inspect(engine)
    if table_name not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def _existing_indexes(engine: Engine, table_name: str) -> set[str]:
    inspector = inspect(engine)
    if table_name not in inspector.get_table_names():
        return set()
    return {str(idx["name"]) for idx in inspector.get_indexes(table_name) if idx.get("name")}


def _dialect_col_type(engine: Engine, col_type: str) -> str:
    if engine.dialect.name == "postgresql":
        return _PG_TYPE_MAP.get(col_type, col_type)
    return col_type


def _add_column_sql(engine: Engine, table_name: str, column_name: str, col_type: str) -> str:
    return f"ALTER TABLE {table_name} ADD COLUMN {column_name} {_dialect_col_type(engine, col_type)}"


def _drop_column_sql(engine: Engine, table_name: str, column_name: str) -> str:
    if engine.dialect.name == "postgresql":
        return f"ALTER TABLE {table_name} DROP COLUMN IF EXISTS {column_name}"
    return f"ALTER TABLE {table_name} DROP COLUMN {column_name}"


def _backfill_demo_flags(engine: Engine, *, dry_run: bool) -> list[R2MigrationStep]:
    """Idempotently mark exact seed.py rows with is_demo=True without touching user rows."""
    steps: list[R2MigrationStep] = []
    tables = set(inspect(engine).get_table_names())

    backfill_specs: tuple[tuple[str, str, tuple[str, ...]], ...] = (
        ("pipelines", "pipeline_id", DEMO_PIPELINE_IDS),
        ("pipeline_runs", "run_id", DEMO_RUN_IDS),
        ("security_events", "event_id", DEMO_EVENT_IDS),
        ("audit_logs", "event_id", DEMO_EVENT_IDS),
    )

    for table_name, key_col, seed_ids in backfill_specs:
        if table_name not in tables:
            continue
        cols = _existing_columns(engine, table_name)
        if ("is_demo" not in cols or key_col not in cols) and not dry_run:
            continue
        if key_col not in cols:
            continue
        placeholders = ", ".join(f":id_{i}" for i in range(len(seed_ids)))
        params = {f"id_{i}": val for i, val in enumerate(seed_ids)}
        if not dry_run:
            with engine.begin() as conn:
                res = conn.execute(
                    text(
                        f"UPDATE {table_name} SET is_demo = :true_val "  # nosec B608
                        f"WHERE {key_col} IN ({placeholders}) AND (is_demo IS NULL OR is_demo = :false_val)"
                    ),
                    {**params, "true_val": True, "false_val": False},
                )
                changed = int(res.rowcount or 0)
        else:
            changed = 0
        steps.append(
            R2MigrationStep(
                table=table_name,
                column="is_demo",
                action="mark_seed_demo",
                sql=f"UPDATE {table_name} SET is_demo = TRUE WHERE {key_col} IN ({', '.join(seed_ids)})",  # nosec B608
                applied=(changed > 0) if not dry_run else False,
            )
        )
    return steps


def upgrade(engine: Engine, *, dry_run: bool = False) -> list[R2MigrationStep]:
    """Idempotently add R1/R2/R4 nullable columns, index, and seed.py is_demo tags."""
    steps: list[R2MigrationStep] = []
    tables = set(inspect(engine).get_table_names())

    specs = (
        ("pipelines", PIPELINES_R2_COLUMNS),
        ("pipeline_runs", PIPELINE_RUNS_R2_COLUMNS),
        ("security_events", SECURITY_EVENTS_R2_COLUMNS),
        ("audit_logs", AUDIT_LOGS_R2_COLUMNS),
    )
    for table_name, columns in specs:
        if table_name not in tables:
            continue
        existing = _existing_columns(engine, table_name)
        for col_name, col_type in columns:
            if col_name in existing:
                continue
            sql = _add_column_sql(engine, table_name, col_name, col_type)
            if not dry_run:
                with engine.begin() as conn:
                    conn.execute(text(sql))
            steps.append(
                R2MigrationStep(
                    table=table_name,
                    column=col_name,
                    action="add_column",
                    sql=sql,
                    applied=not dry_run,
                )
            )

    if "security_events" in tables:
        ev_cols = _existing_columns(engine, "security_events")
        indexes = _existing_indexes(engine, "security_events")
        for idx_name, col_name in _SECURITY_EVENT_INDEXES:
            if (col_name in ev_cols or dry_run) and idx_name not in indexes:
                idx_sql = (
                    f"CREATE INDEX IF NOT EXISTS {idx_name} "
                    f"ON security_events ({col_name})"
                )
                if not dry_run:
                    with engine.begin() as conn:
                        conn.execute(text(idx_sql))
                steps.append(
                    R2MigrationStep(
                        table="security_events",
                        column=col_name,
                        action="create_index",
                        sql=idx_sql,
                        applied=not dry_run,
                    )
                )

    steps.extend(_backfill_demo_flags(engine, dry_run=dry_run))
    return steps


def downgrade(engine: Engine, *, dry_run: bool = False) -> list[R2MigrationStep]:
    """Idempotently remove R1/R2/R4 columns and index cleanly on SQLite & PostgreSQL."""
    steps: list[R2MigrationStep] = []
    tables = set(inspect(engine).get_table_names())

    if "security_events" in tables:
        existing_idx = _existing_indexes(engine, "security_events")
        for idx_name, col_name in reversed(_SECURITY_EVENT_INDEXES):
            if idx_name not in existing_idx:
                continue
            drop_idx_sql = f"DROP INDEX IF EXISTS {idx_name}"
            if not dry_run:
                with engine.begin() as conn:
                    conn.execute(text(drop_idx_sql))
            steps.append(
                R2MigrationStep(
                    table="security_events",
                    column=col_name,
                    action="drop_index",
                    sql=drop_idx_sql,
                    applied=not dry_run,
                )
            )

    specs = (
        ("audit_logs", tuple(reversed(AUDIT_LOGS_R2_COLUMNS))),
        ("security_events", tuple(reversed(SECURITY_EVENTS_R2_COLUMNS))),
        ("pipeline_runs", tuple(reversed(PIPELINE_RUNS_R2_COLUMNS))),
        ("pipelines", tuple(reversed(PIPELINES_R2_COLUMNS))),
    )
    for table_name, columns in specs:
        if table_name not in tables:
            continue
        existing = _existing_columns(engine, table_name)
        for col_name, _col_type in columns:
            if col_name not in existing:
                continue
            sql = _drop_column_sql(engine, table_name, col_name)
            if not dry_run:
                with engine.begin() as conn:
                    conn.execute(text(sql))
            steps.append(
                R2MigrationStep(
                    table=table_name,
                    column=col_name,
                    action="drop_column",
                    sql=sql,
                    applied=not dry_run,
                )
            )
    return steps


def count_demo_rows(engine: Engine) -> dict[str, int]:
    """Count rows flagged is_demo=True across core tables (read-only)."""
    tables = set(inspect(engine).get_table_names())
    counts: dict[str, int] = {}
    for table_name in ("audit_logs", "security_events", "pipeline_runs", "pipelines"):
        if table_name not in tables or "is_demo" not in _existing_columns(engine, table_name):
            continue
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
            raise ValueError(f"Unsafe table name: {table_name!r}")
        with engine.connect() as conn:
            val = conn.execute(
                text(f"SELECT COUNT(*) FROM {table_name} WHERE is_demo = :true_val"),  # nosec B608
                {"true_val": True},
            ).scalar()
        counts[table_name] = int(val or 0)
    return counts


def purge_demo_rows(engine: Engine, *, dry_run: bool = False) -> dict[str, int]:
    """Delete rows with is_demo=True in foreign-key safe order and return deleted counts."""
    counts = count_demo_rows(engine)
    if dry_run:
        return {tbl: 0 for tbl in counts}
    deleted: dict[str, int] = {}
    with engine.begin() as conn:
        for table_name in ("audit_logs", "security_events", "pipeline_runs", "pipelines"):
            if table_name not in counts:
                continue
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
                raise ValueError(f"Unsafe table name: {table_name!r}")
            res = conn.execute(
                text(f"DELETE FROM {table_name} WHERE is_demo = :true_val"),  # nosec B608
                {"true_val": True},
            )
            deleted[table_name] = int(res.rowcount or 0)
    return deleted
