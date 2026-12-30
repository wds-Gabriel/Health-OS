"""Shared pytest fixtures using isolated in-memory SQLite databases."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from src.config.settings import Settings
from src.database.engine import create_db_engine, get_session_factory, init_db
from src.database.repositories import HealthRepository


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url="sqlite:///:memory:",
        timezone="America/Sao_Paulo",
        weekly_workout_goal=4,
        workday_start_hour=7,
        workday_end_hour=22,
        min_free_slot_minutes=45,
        scale_outlier_threshold_pct=2.5,
        inbox_dir=tmp_path / "inbox",
        processed_dir=tmp_path / "processed",
        dashboard_base_url="http://localhost:8501",
        report_channel="email",
        email_from="health@example.com",
        email_to="user@example.com",
    )


@pytest.fixture()
def db_engine() -> Iterator[Engine]:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Iterator[Session]:
    factory = get_session_factory(db_engine)
    session = factory()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture()
def repo(db_session: Session) -> HealthRepository:
    return HealthRepository(db_session)
