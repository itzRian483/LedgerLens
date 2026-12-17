"""SQLite database configuration and session management."""

import os
from collections.abc import Generator
from contextlib import closing
from typing import Any

from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_DATABASE_URL = "sqlite:///./ledgerlens.db"


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def resolve_database_url(database_url: str | None = None) -> str:
    """Resolve the database URL, falling back to DEFAULT_DATABASE_URL when empty."""
    raw_url = database_url if database_url is not None else os.getenv("DATABASE_URL")
    cleaned = (raw_url or "").strip()
    return cleaned or DEFAULT_DATABASE_URL


def _is_sqlite_url(url: str) -> bool:
    """Return True when the SQLAlchemy URL targets a SQLite backend."""
    return make_url(url).get_backend_name().lower() == "sqlite"


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enforce foreign key constraints on every SQLite connection."""
    with closing(dbapi_connection.cursor()) as cursor:
        cursor.execute("PRAGMA foreign_keys=ON")


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy engine with SQLite foreign-key enforcement."""
    url = resolve_database_url(database_url)
    is_sqlite = _is_sqlite_url(url)
    connect_args = {"check_same_thread": False} if is_sqlite else {}

    db_engine = create_engine(url, connect_args=connect_args)
    if is_sqlite:
        event.listen(db_engine, "connect", _enable_sqlite_foreign_keys)
    return db_engine


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(target_engine: Engine | None = None) -> None:
    """Create database tables if they do not already exist."""
    import app.models  # noqa: F401  Ensure ORM models are registered on Base.metadata.

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and close it afterward."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
