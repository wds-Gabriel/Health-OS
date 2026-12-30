"""Tests for setup & connectivity checker CLI."""

from __future__ import annotations

from pathlib import Path

from src.config.settings import Settings
from src.reporting.check_setup import run_setup_checks


def test_check_setup_reports_missing_integrations_cleanly(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        inbox_dir=inbox,
        processed_dir=tmp_path / "processed",
        google_credentials_path=tmp_path / "credentials.json",
        google_token_path=tmp_path / "token.json",
    )

    items = {item.component: item for item in run_setup_checks(settings, live=False)}
    assert items["INBOX_DIR"].status == "ok"
    assert items["Gemini API"].status == "missing"
    assert items["Google Calendar/Tasks"].status == "missing"
    assert items["Email SMTP"].status == "missing"
