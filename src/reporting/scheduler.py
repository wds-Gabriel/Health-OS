"""APScheduler runner for automated daily pipeline execution (RF06)."""

from __future__ import annotations

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from src.config.logging import configure_logging, get_logger
from src.config.settings import Settings, get_settings
from src.reporting.daily_job import run_daily_pipeline

logger = get_logger(__name__)


def create_scheduler(settings: Settings | None = None) -> BlockingScheduler:
    """Create a configured BlockingScheduler targeting `America/Sao_Paulo` at 07:00 by default."""
    cfg = settings or get_settings()
    scheduler = BlockingScheduler(timezone=cfg.tzinfo)
    trigger = CronTrigger(
        hour=cfg.daily_job_hour,
        minute=cfg.daily_job_minute,
        timezone=cfg.tzinfo,
    )
    scheduler.add_job(
        func=run_daily_pipeline,
        trigger=trigger,
        kwargs={"settings": cfg, "dry_run": False},
        id="personal_health_os_daily_report",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    return scheduler


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "Starting Personal Health OS scheduler",
        extra={
            "context": {
                "timezone": settings.timezone,
                "hour": settings.daily_job_hour,
                "minute": settings.daily_job_minute,
            }
        },
    )
    scheduler = create_scheduler(settings)
    scheduler.start()


if __name__ == "__main__":
    main()
