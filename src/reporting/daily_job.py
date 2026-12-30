"""End-to-end idempotent daily pipeline CLI (`python -m src.reporting.daily_job --dry-run`)."""

from __future__ import annotations

import argparse
from datetime import date, datetime

from pydantic import BaseModel
from sqlalchemy import Engine

from src.ai.service import AIAnalyzerProtocol, create_analyzer
from src.config.logging import configure_logging, get_logger
from src.config.settings import Settings, get_settings
from src.database.engine import create_db_engine, init_db, session_scope
from src.database.models import utc_now
from src.database.repositories import HealthRepository
from src.etl.calendar_metrics import sync_calendar_and_tasks
from src.etl.metrics import build_daily_snapshot
from src.ingestion.google.calendar_client import GoogleCalendarClient
from src.ingestion.google.interfaces import CalendarProvider, TasksProvider
from src.ingestion.google.tasks_client import GoogleTasksClient
from src.ingestion.pipeline import IngestionService
from src.reporting.dispatchers import ReportDispatcherProtocol, create_dispatcher
from src.reporting.renderer import render_report_html, render_report_markdown

logger = get_logger(__name__)


class DailyJobResult(BaseModel):
    """Structured result returned by `run_daily_pipeline`."""

    report_date: date
    ingested_files: int
    google_synced: bool
    classification: str
    dispatched: bool
    dry_run: bool
    markdown_report: str


def run_daily_pipeline(
    settings: Settings | None = None,
    engine: Engine | None = None,
    reference_date: date | None = None,
    dry_run: bool = False,
    skip_google: bool = False,
    use_mock_ai: bool = False,
    calendar_provider: CalendarProvider | None = None,
    tasks_provider: TasksProvider | None = None,
    ai_analyzer: AIAnalyzerProtocol | None = None,
    dispatcher: ReportDispatcherProtocol | None = None,
) -> DailyJobResult:
    """Execute ingestion, Google sync, deterministic ETL, AI analysis, DB upsert, and dispatch."""
    cfg = settings or get_settings()
    target_date = reference_date or datetime.now(cfg.tzinfo).date()
    active_engine = engine or create_db_engine(cfg.database_url)
    init_db(active_engine)

    ingested_count = 0
    google_synced = False

    with session_scope(active_engine) as session:
        repo = HealthRepository(session)

        # 1) Ingest any pending files in INBOX_DIR (configured via .env)
        ingestion = IngestionService(repository=repo, timezone=cfg.timezone)
        summaries = ingestion.ingest_inbox_dir(
            inbox_dir=cfg.inbox_dir,
            processed_dir=cfg.processed_dir,
            move_processed=not dry_run,
        )
        ingested_count = len(summaries)

        # 2) Sync Google Calendar & Tasks (isolated behind protocols)
        if not skip_google:
            cal = calendar_provider
            tsk = tasks_provider
            if cal is None and tsk is None:
                if cfg.google_token_path.exists():
                    cal = GoogleCalendarClient(
                        credentials_path=cfg.google_credentials_path,
                        token_path=cfg.google_token_path,
                        timezone=cfg.timezone,
                    )
                    tsk = GoogleTasksClient(
                        credentials_path=cfg.google_credentials_path,
                        token_path=cfg.google_token_path,
                        timezone=cfg.timezone,
                    )
                else:
                    logger.info(
                        "Google OAuth token not found; skipping external calendar/tasks sync",
                        extra={"context": {"token_path": str(cfg.google_token_path)}},
                    )
            if cal is not None and tsk is not None:
                sync_calendar_and_tasks(
                    repository=repo,
                    calendar_provider=cal,
                    tasks_provider=tsk,
                    reference_date=target_date,
                    settings=cfg,
                )
                google_synced = True

        # 3) Run deterministic ETL (no math delegated to LLM)
        snapshot = build_daily_snapshot(
            repository=repo,
            reference_date=target_date,
            settings=cfg,
        )

        # 4) Run isolated AI analysis over validated snapshot
        analyzer = ai_analyzer or create_analyzer(cfg, use_mock=use_mock_ai)
        analysis = analyzer.analyze(snapshot)

        # 5) Render condensed Markdown & HTML reports
        markdown_body = render_report_markdown(
            snapshot=snapshot,
            analysis=analysis,
            dashboard_base_url=cfg.dashboard_base_url,
        )
        html_body = render_report_html(
            snapshot=snapshot,
            analysis=analysis,
            dashboard_base_url=cfg.dashboard_base_url,
        )

        subject = (
            f"[Personal Health OS] Relatório {target_date.isoformat()} — "
            f"{analysis.day_classification.value.upper()}"
        )

        # 6) Dispatch or print dry-run
        active_dispatcher = dispatcher or create_dispatcher(cfg, dry_run=dry_run)
        dispatched = False
        sent_timestamp = None

        if dry_run:
            active_dispatcher.send(target_date, subject, markdown_body, html_body)
        else:
            active_dispatcher.send(target_date, subject, markdown_body, html_body)
            if cfg.report_channel != "none":
                dispatched = True
                sent_timestamp = utc_now()

        # 7) Persist idempotently in daily_reports
        repo.upsert_daily_report(
            report_date=target_date,
            classification=analysis.day_classification.value,
            metrics_snapshot_json=snapshot.model_dump(mode="json"),
            ai_summary_md=markdown_body,
            ai_payload_json=analysis.model_dump(mode="json"),
            sent_at=sent_timestamp,
        )

    logger.info(
        "Daily pipeline finished",
        extra={
            "context": {
                "report_date": target_date.isoformat(),
                "ingested_files": ingested_count,
                "google_synced": google_synced,
                "classification": analysis.day_classification.value,
                "dry_run": dry_run,
                "dispatched": dispatched,
            }
        },
    )

    return DailyJobResult(
        report_date=target_date,
        ingested_files=ingested_count,
        google_synced=google_synced,
        classification=analysis.day_classification.value,
        dispatched=dispatched,
        dry_run=dry_run,
        markdown_report=markdown_body,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Executa o pipeline diário do Personal Health OS."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa o pipeline completo e imprime o relatório sem disparar envio externo.",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Data de referência no formato YYYY-MM-DD (padrão: hoje no timezone configurado).",
    )
    parser.add_argument(
        "--skip-google",
        action="store_true",
        help="Ignora sincronização com Google Calendar e Tasks.",
    )
    parser.add_argument(
        "--use-mock-ai",
        action="store_true",
        help="Usa analisador offline determinístico em vez da Gemini API.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    ref_date = date.fromisoformat(args.date) if args.date else None
    run_daily_pipeline(
        settings=settings,
        reference_date=ref_date,
        dry_run=args.dry_run,
        skip_google=args.skip_google,
        use_mock_ai=args.use_mock_ai,
    )


if __name__ == "__main__":
    main()
