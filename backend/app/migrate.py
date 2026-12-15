"""Unified idempotent migration CLI for G1 columns and Phase B/C/E security tables.

Usage:
    python -m backend.app.migrate upgrade [--dry-run] [--database-url URL] [--json]
    python -m backend.app.migrate downgrade [--dry-run] [--database-url URL] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, inspect, text

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = Path(__file__).resolve().parents[1]
for _path_entry in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if _path_entry not in sys.path:
        sys.path.insert(0, _path_entry)

from app.config import get_settings, normalize_database_url  # noqa: E402
from app.migrations import g1_additive_columns, r2_real_scans_and_demo  # noqa: E402
from security.access.migrations import (  # noqa: E402
    m001_jit_grants,
    m002_mfa_enrollments,
    m003_access_audit_logs,
)
from security.response.migrations import m001_response_action_logs  # noqa: E402
from security.secrets.protection.migrations import m001_secret_rotation_logs  # noqa: E402


def _table_migrations() -> tuple[tuple[str, tuple[str, ...], Any], ...]:
    return (
        ("response_action_logs", ("response_action_logs",), m001_response_action_logs),
        ("access_jit_grants", ("jit_role_grants",), m001_jit_grants),
        ("access_mfa_tables", ("mfa_enrollments", "mfa_used_tokens"), m002_mfa_enrollments),
        ("access_audit_logs", ("access_audit_logs",), m003_access_audit_logs),
        ("secret_rotation_logs", ("secret_rotation_logs",), m001_secret_rotation_logs),
    )


def _count_rows(engine: Engine, table_name: str) -> int:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
        raise ValueError(f"Unsafe table name: {table_name!r}")
    with engine.connect() as conn:
        res = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()  # nosec B608
    return int(res or 0)


def collect_downgrade_row_counts(engine: Engine) -> dict[str, int]:
    """Inspect row counts of tables that downgrade will drop or alter."""
    existing = set(inspect(engine).get_table_names())
    counts: dict[str, int] = {}
    for _, expected_tables, _ in reversed(_table_migrations()):
        for tbl in expected_tables:
            if tbl in existing:
                counts[tbl] = _count_rows(engine, tbl)
    return counts


def run_migrations(
    engine: Engine,
    *,
    direction: str = "upgrade",
    dry_run: bool = False,
    yes: bool = False,
) -> list[dict[str, Any]]:
    """Run all additive migrations idempotently in upgrade, downgrade, or purge-demo order."""
    if direction not in {"upgrade", "downgrade", "purge-demo"}:
        raise ValueError(f"Unsupported migration direction: {direction!r}")

    existing_tables = set(inspect(engine).get_table_names())
    report: list[dict[str, Any]] = []

    if direction == "purge-demo":
        demo_counts = r2_real_scans_and_demo.count_demo_rows(engine)
        for tbl, cnt in demo_counts.items():
            sys.stdout.write(f"[purge-demo] table '{tbl}' demo rows: {cnt}\n")
        if not dry_run and not yes:
            raise ValueError(
                "Destructive purge-demo refused without --yes confirmation "
                f"(demo rows found: {demo_counts})"
            )
        deleted_counts = r2_real_scans_and_demo.purge_demo_rows(engine, dry_run=dry_run)
        report.append(
            {
                "name": "purge_demo_rows",
                "action": "purge-demo",
                "dry_run": dry_run,
                "found_counts": demo_counts,
                "deleted_counts": deleted_counts,
            }
        )
        return report

    if direction == "upgrade":
        g1_steps = g1_additive_columns.upgrade(engine, dry_run=dry_run)
        report.append(
            {
                "name": "g1_additive_columns",
                "action": "upgrade",
                "dry_run": dry_run,
                "steps": [
                    {"table": s.table, "column": s.column, "sql": s.sql, "applied": s.applied}
                    for s in g1_steps
                ],
            }
        )
        r2_steps = r2_real_scans_and_demo.upgrade(engine, dry_run=dry_run)
        report.append(
            {
                "name": "r2_real_scans_and_demo",
                "action": "upgrade",
                "dry_run": dry_run,
                "steps": [
                    {"table": s.table, "column": s.column, "action": s.action, "sql": s.sql, "applied": s.applied}
                    for s in r2_steps
                ],
            }
        )
        for name, expected_tables, mod in _table_migrations():
            missing = [t for t in expected_tables if t not in existing_tables]
            if missing and not dry_run:
                mod.upgrade(engine)
            report.append(
                {
                    "name": name,
                    "action": "upgrade",
                    "dry_run": dry_run,
                    "tables": list(expected_tables),
                    "pending_tables": missing,
                    "applied": bool(missing) and not dry_run,
                }
            )
    else:
        drop_counts = collect_downgrade_row_counts(engine)
        for tbl, cnt in drop_counts.items():
            sys.stdout.write(f"[downgrade] table '{tbl}' current rows: {cnt}\n")
        if not dry_run and not yes:
            raise ValueError(
                "Destructive downgrade refused without --yes confirmation "
                f"(tables affected: {drop_counts})"
            )
        for name, expected_tables, mod in reversed(_table_migrations()):
            present = [t for t in expected_tables if t in existing_tables]
            if present and not dry_run:
                mod.downgrade(engine)
            report.append(
                {
                    "name": name,
                    "action": "downgrade",
                    "dry_run": dry_run,
                    "tables": list(expected_tables),
                    "present_tables": present,
                    "applied": bool(present) and not dry_run,
                }
            )
        r2_steps = r2_real_scans_and_demo.downgrade(engine, dry_run=dry_run)
        report.append(
            {
                "name": "r2_real_scans_and_demo",
                "action": "downgrade",
                "dry_run": dry_run,
                "steps": [
                    {"table": s.table, "column": s.column, "action": s.action, "sql": s.sql, "applied": s.applied}
                    for s in r2_steps
                ],
            }
        )
        g1_steps = g1_additive_columns.downgrade(engine, dry_run=dry_run)
        report.append(
            {
                "name": "g1_additive_columns",
                "action": "downgrade",
                "dry_run": dry_run,
                "steps": [
                    {"table": s.table, "column": s.column, "sql": s.sql, "applied": s.applied}
                    for s in g1_steps
                ],
            }
        )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.app.migrate",
        description="Idempotent PipelineGuard additive DB migration runner",
    )
    parser.add_argument(
        "direction",
        choices=["upgrade", "downgrade", "purge-demo"],
        nargs="?",
        default="upgrade",
    )
    parser.add_argument("--database-url", default=None, help="SQLAlchemy DB URL (defaults to settings)")
    parser.add_argument("--dry-run", action="store_true", help="Inspect and print planned DDL without executing")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive downgrade or purge-demo operation")
    parser.add_argument("--json", action="store_true", help="Print structured JSON summary")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_url = normalize_database_url(args.database_url or get_settings().database_url)
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args, pool_pre_ping=True)
    try:
        try:
            summary = run_migrations(
                engine,
                direction=args.direction,
                dry_run=args.dry_run,
                yes=bool(getattr(args, "yes", False)),
            )
        except ValueError as exc:
            sys.stderr.write(f"Error: {exc}\n")
            return 2
    finally:
        engine.dispose()

    if args.json:
        sys.stdout.write(json.dumps({"direction": args.direction, "dry_run": args.dry_run, "results": summary}, indent=2) + "\n")
    else:
        for item in summary:
            sys.stdout.write(
                f"[{args.direction}{' dry-run' if args.dry_run else ''}] {item['name']}\n"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
