"""G1 additive nullable columns migration for security_events and pipeline_runs.

Works identically on SQLite and PostgreSQL by inspecting existing columns first
so repeated upgrade() or downgrade() invocations remain strictly idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, inspect, text

SECURITY_EVENTS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("file_path", "VARCHAR(500)"),
    ("line_number", "INTEGER"),
    ("code_snippet", "TEXT"),
)

PIPELINE_RUNS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("risk_score", "INTEGER"),
)


@dataclass(frozen=True)
class ColumnMigrationStep:
    """Single planned or executed DDL step for reporting / dry-run visibility."""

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


def _add_column_sql(table_name: str, column_name: str, column_type: str) -> str:
    return f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"


def _drop_column_sql(engine: Engine, table_name: str, column_name: str) -> str:
    if engine.dialect.name == "postgresql":
        return f"ALTER TABLE {table_name} DROP COLUMN IF EXISTS {column_name}"
    return f"ALTER TABLE {table_name} DROP COLUMN {column_name}"


def upgrade(engine: Engine, *, dry_run: bool = False) -> list[ColumnMigrationStep]:
    """Idempotently add nullable G1 columns to security_events and pipeline_runs."""
    steps: list[ColumnMigrationStep] = []
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    specs = (
        ("security_events", SECURITY_EVENTS_COLUMNS),
        ("pipeline_runs", PIPELINE_RUNS_COLUMNS),
    )
    for table_name, columns in specs:
        if table_name not in tables:
            continue
        existing = _existing_columns(engine, table_name)
        for col_name, col_type in columns:
            if col_name in existing:
                continue
            sql = _add_column_sql(table_name, col_name, col_type)
            if not dry_run:
                with engine.begin() as conn:
                    conn.execute(text(sql))
            steps.append(
                ColumnMigrationStep(
                    table=table_name,
                    column=col_name,
                    action="add_column",
                    sql=sql,
                    applied=not dry_run,
                )
            )
    return steps


def downgrade(engine: Engine, *, dry_run: bool = False) -> list[ColumnMigrationStep]:
    """Idempotently remove G1 nullable columns if present (reverse migration)."""
    steps: list[ColumnMigrationStep] = []
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    specs = (
        ("pipeline_runs", tuple(reversed(PIPELINE_RUNS_COLUMNS))),
        ("security_events", tuple(reversed(SECURITY_EVENTS_COLUMNS))),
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
                ColumnMigrationStep(
                    table=table_name,
                    column=col_name,
                    action="drop_column",
                    sql=sql,
                    applied=not dry_run,
                )
            )
    return steps
