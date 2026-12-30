"""Smoke test verifying the Streamlit dashboard boots and renders all 4 tabs without errors."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.config.settings import get_settings
from src.database.engine import create_db_engine
from src.database.seed import seed_development_data


def test_streamlit_dashboard_starts_and_renders_with_seed_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "streamlit_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    engine = create_db_engine(db_url)
    seed_development_data(engine=engine, days=14)
    engine.dispose()

    app_path = Path(__file__).resolve().parent.parent / "src" / "app" / "main.py"
    app = AppTest.from_file(str(app_path), default_timeout=20)
    app.run()

    assert not app.exception
    assert len(app.title) >= 1
    assert app.title[0].value == "Personal Health OS"
    assert len(app.tabs) == 4

    get_settings.cache_clear()
