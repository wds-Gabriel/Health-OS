"""SQLAlchemy engine and session management supporting PostgreSQL and SQLite."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from src.config.settings import get_settings
from src.database.models import Base


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy Engine for PostgreSQL or SQLite."""
    url = database_url or get_settings().database_url
    connect_args: dict[str, object] = {}

    if url.startswith("sqlite:///"):
        db_path_str = url.removeprefix("sqlite:///")
        if db_path_str != ":memory:":
            Path(db_path_str).parent.mkdir(parents=True, exist_ok=True)
        connect_args["check_same_thread"] = False

    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def get_engine(database_url: str | None = None) -> Engine:
    """Convenience wrapper returning an Engine."""
    return create_db_engine(database_url)


def get_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a SQLAlchemy sessionmaker bound to `engine`."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create all tables if they do not exist (primarily for tests/bootstrap)."""
    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    """Provide a transactional scope around a series of operations."""
    active_engine = engine or create_db_engine()
    factory = get_session_factory(active_engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
