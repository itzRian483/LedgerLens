"""Shared pytest fixtures using an isolated temporary SQLite database."""

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app import database


@pytest.fixture(autouse=True)
def isolated_test_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[Engine, None, None]:
    """Point the application at a temporary SQLite database for every test."""
    db_path = tmp_path / "test_ledgerlens.db"
    test_db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", test_db_url)

    test_engine = database.create_db_engine(test_db_url)
    test_session_local = sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )

    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_session_local)
    database.init_db(test_engine)

    try:
        yield test_engine
    finally:
        test_engine.dispose()


@pytest.fixture()
def db_session(isolated_test_db: Engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session bound to the temporary test database."""
    yield from database.get_db()
