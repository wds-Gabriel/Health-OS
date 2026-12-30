"""End-to-end tests for daily_job --dry-run and EmailDispatcher."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import Engine

from src.config.settings import Settings
from src.database.engine import session_scope
from src.database.repositories import HealthRepository
from src.database.seed import seed_development_data
from src.ingestion.google.mock_clients import MockCalendarProvider, MockTasksProvider
from src.reporting.daily_job import run_daily_pipeline
from src.reporting.dispatchers import EmailDispatcher


def test_daily_job_dry_run_end_to_end_and_idempotent(
    db_engine: Engine,
    test_settings: Settings,
    capsys: object,
) -> None:
    ref_date = date(2026, 12, 24)
    seed_development_data(engine=db_engine, days=14, end_date=ref_date)

    # Place a CSV in inbox to confirm ingestion step executes cleanly
    test_settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    sample_src = Path(__file__).resolve().parent.parent / "data" / "samples" / "chrome_scale_sample.csv"
    (test_settings.inbox_dir / "scale.csv").write_bytes(sample_src.read_bytes())

    first = run_daily_pipeline(
        settings=test_settings,
        engine=db_engine,
        reference_date=ref_date,
        dry_run=True,
        use_mock_ai=True,
        calendar_provider=MockCalendarProvider(),
        tasks_provider=MockTasksProvider(),
    )
    second = run_daily_pipeline(
        settings=test_settings,
        engine=db_engine,
        reference_date=ref_date,
        dry_run=True,
        use_mock_ai=True,
        calendar_provider=MockCalendarProvider(),
        tasks_provider=MockTasksProvider(),
    )

    assert first.dry_run is True
    assert first.dispatched is False
    assert first.google_synced is True
    assert first.ingested_files == 1
    assert f"/?date={ref_date.isoformat()}" in first.markdown_report
    assert second.classification == first.classification

    with session_scope(db_engine) as session:
        repo = HealthRepository(session)
        reports = repo.list_daily_reports()
        assert len(reports) == 1
        assert reports[0].sent_at is None


def test_email_dispatcher_sends_multipart_html_and_plain_via_smtp() -> None:
    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance

    with patch("src.reporting.dispatchers.smtplib.SMTP", return_value=mock_smtp_cm) as smtp_cls:
        dispatcher = EmailDispatcher(
            host="smtp.example.com",
            port=587,
            use_tls=True,
            username="bot@example.com",
            password="app-password",
            email_from="bot@example.com",
            email_to="me@example.com",
        )
        dispatcher.send(
            report_date=date(2026, 12, 24),
            subject="[Personal Health OS] Relatório 2026-12-24",
            markdown_body="# Relatório Markdown",
            html_body="<html><body><h1>Relatório HTML</h1></body></html>",
        )

    smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=30)
    mock_smtp_instance.starttls.assert_called_once()
    mock_smtp_instance.login.assert_called_once_with("bot@example.com", "app-password")
    mock_smtp_instance.send_message.assert_called_once()
    sent_msg = mock_smtp_instance.send_message.call_args[0][0]
    assert sent_msg["To"] == "me@example.com"
    assert sent_msg.is_multipart()
