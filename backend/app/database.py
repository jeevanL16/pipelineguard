from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get_settings, normalize_database_url

DATABASE_URL = normalize_database_url(get_settings().database_url)

is_sqlite = DATABASE_URL.startswith("sqlite")
connect_args: dict[str, object] = (
    {"check_same_thread": False, "timeout": 15.0} if is_sqlite else {"connect_timeout": 10}
)
engine_kwargs: dict[str, object] = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
}
if not is_sqlite:
    engine_kwargs["pool_timeout"] = 15
    engine_kwargs["pool_recycle"] = 1800

engine = create_engine(DATABASE_URL, **engine_kwargs)

if engine.dialect.name == "sqlite":
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
