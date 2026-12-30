"""Daily reporting, dispatchers, and scheduling package."""

from src.reporting.dispatchers import (
    CompositeDispatcher,
    ConsoleDispatcher,
    EmailDispatcher,
    ReportDispatcherProtocol,
    TelegramDispatcher,
    create_dispatcher,
)
from src.reporting.renderer import (
    build_dashboard_day_url,
    render_report_html,
    render_report_markdown,
)

__all__ = [
    "CompositeDispatcher",
    "ConsoleDispatcher",
    "EmailDispatcher",
    "ReportDispatcherProtocol",
    "TelegramDispatcher",
    "build_dashboard_day_url",
    "create_dispatcher",
    "render_report_html",
    "render_report_markdown",
]
