"""Scale and p95 latency benchmark seeding 20 pipelines + 5,000 findings cleanly in SQLite or PostgreSQL."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.auth import hash_password  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.audit_log import AuditLog  # noqa: E402
from app.models.pipeline import Pipeline  # noqa: E402
from app.models.pipeline_run import PipelineRun  # noqa: E402
from app.models.security_event import SecurityEvent  # noqa: E402


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(0.95 * (len(ordered) - 1))))
    return ordered[idx]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.getenv("PIPELINEGUARD_LOAD_DATABASE_URL", ""),
        help="Optional isolated SQLAlchemy DSN (e.g. postgresql+psycopg2://...); defaults to temp SQLite",
    )
    args = parser.parse_args(argv)

    external_db = bool(args.database_url.strip())
    tmpdir: Path | None = None
    if external_db:
        db_url = args.database_url.strip()
        engine = create_engine(db_url, pool_pre_ping=True)
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
    else:
        tmpdir = Path(tempfile.mkdtemp(prefix="pg_load_"))
        db_path = tmpdir / "load.db"
        db_url = f"sqlite:///{db_path.as_posix()}"
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine)

    origin = "https://bench.example.test"
    password = secrets.token_urlsafe(20)
    os.environ.update(
        {
            "PIPELINEGUARD_ENV": "production",
            "PIPELINEGUARD_LOOPBACK_ACCESS": "false",
            "PIPELINEGUARD_SERVE_DASHBOARD": "false",
            "PIPELINEGUARD_ALLOWED_HOSTS": "bench.example.test",
            "PIPELINEGUARD_ALLOWED_ORIGINS": origin,
            "PIPELINEGUARD_DASHBOARD_USERNAME": "operator",
            "PIPELINEGUARD_DASHBOARD_PASSWORD_HASH": hash_password(password),
            "PIPELINEGUARD_JWT_SECRET": secrets.token_urlsafe(32),
            "PIPELINEGUARD_SCANNER_API_TOKEN": secrets.token_urlsafe(32),
            "DATABASE_URL": db_url,
        }
    )
    get_settings.cache_clear()

    dialect_label = "postgresql" if db_url.startswith("postgresql") else "sqlite"

    with Session(engine) as db:
        pipes: list[Pipeline] = []
        for i in range(1, 21):
            p = Pipeline(
                pipeline_id=f"pipe-load-{i:02d}",
                name=f"org/service-{i:02d}",
                repository=f"https://github.com/org/service-{i:02d}",
                branch="main",
                status="ACTIVE",
                last_scan_status="done",
                last_scan_files=2,
                is_demo=False,
            )
            pipes.append(p)
        db.add_all(pipes)
        db.flush()

        runs = [
            PipelineRun(
                run_id=f"run-load-{i:02d}",
                pipeline_id=p.id,
                branch="main",
                status="FAILED" if i % 3 == 0 else "SUCCESS",
                risk_score=85 if i % 3 == 0 else 20,
                is_demo=False,
            )
            for i, p in enumerate(pipes, 1)
        ]
        db.add_all(runs)

        events: list[SecurityEvent] = []
        audits: list[AuditLog] = []
        severities = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
        statuses = ("OPEN", "INVESTIGATING", "RESOLVED", "FALSE_POSITIVE")
        for idx in range(5000):
            pid = f"pipe-load-{(idx % 20) + 1:02d}"
            ev_id = f"EVT-LOAD-{idx:05d}"
            sev = severities[idx % 4]
            st = statuses[idx % 4]
            events.append(
                SecurityEvent(
                    event_id=ev_id,
                    pipeline_id=pid,
                    source="workflow",
                    event_type="PG-WF-001",
                    severity=sev,
                    risk_score=95 if sev == "CRITICAL" else 65,
                    status=st,
                    description=f"Seeded load finding #{idx}",
                    file_path=".github/workflows/ci.yml",
                    line_number=(idx % 40) + 1,
                    code_snippet="run: echo test",
                    is_demo=False,
                )
            )
            if idx < 500:
                audits.append(
                    AuditLog(
                        event_id=ev_id,
                        previous_status="OPEN",
                        new_status=st,
                        actor="operator",
                        reason="load benchmark",
                        is_demo=False,
                    )
                )
        db.bulk_save_objects(events)
        db.bulk_save_objects(audits)
        db.commit()

    app = create_app()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app, base_url=origin, client=("127.0.0.1", 40000))
    try:
        login = client.post(
            "/api/auth/login",
            headers={"Origin": origin, "X-PipelineGuard-CSRF": "1"},
            json={"username": "operator", "password": password, "browser_session": True},
        )
        assert login.status_code == 200

        endpoints = [
            ("GET /api/pipelines?limit=200", "/api/pipelines?limit=200&offset=0", 20),
            ("GET /api/events?limit=200", "/api/events?limit=200&offset=0", 5000),
            ("GET /api/events?pipeline_id=pipe-load-01&limit=200", "/api/events?pipeline_id=pipe-load-01&limit=200&offset=0", 250),
            ("GET /api/runs?limit=200", "/api/runs?limit=200&offset=0", 20),
            ("GET /api/audit-logs?limit=200", "/api/audit-logs?limit=200&offset=0", 500),
        ]

        print(f"LOAD_BENCHMARK_TARGET: dialect={dialect_label}")
        all_ok = True
        for label, url, expected_total in endpoints:
            samples_ms: list[float] = []
            for _ in range(25):
                t0 = time.perf_counter()
                resp = client.get(url)
                dt = (time.perf_counter() - t0) * 1000.0
                assert resp.status_code == 200
                assert int(resp.headers["X-Total-Count"]) == expected_total
                samples_ms.append(dt)
            p50 = statistics.median(samples_ms)
            p95 = _p95(samples_ms)
            mx = max(samples_ms)
            if p95 >= 300.0:
                all_ok = False
            print(f"BENCH [{dialect_label}] {label:<50s} total={expected_total:5d} p50={p50:6.2f}ms p95={p95:6.2f}ms max={mx:6.2f}ms")

        return 0 if all_ok else 1
    finally:
        client.close()
        if external_db:
            Base.metadata.drop_all(engine)
        engine.dispose()
        get_settings.cache_clear()
        if tmpdir is not None:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
