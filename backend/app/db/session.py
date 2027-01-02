"""SQLAlchemy database engine and session management.

Supports PostgreSQL/TimescaleDB in production via DATABASE_URL and defaults to
SQLite for zero-config local execution and automated tests.
"""

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine():
    settings = get_settings()
    url = settings.DATABASE_URL
    connect_args = {}
    engine_kwargs: dict = {"future": True, "pool_pre_ping": True}

    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False, "timeout": 30}
        engine_kwargs["connect_args"] = connect_args
    else:
        engine_kwargs["pool_size"] = 10
        engine_kwargs["max_overflow"] = 20

    eng = create_engine(url, **engine_kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.close()

    return eng


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    # Ensure all models are imported before metadata creation
    from app.models import entities  # noqa: F401

    Base.metadata.create_all(bind=engine)
