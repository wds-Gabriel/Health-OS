"""Isolated external report dispatchers (Email SMTP primary, Telegram optional, Console dry-run)."""

from __future__ import annotations

import smtplib
from datetime import date
from email.message import EmailMessage
from typing import Protocol

import httpx

from src.config.logging import get_logger
from src.config.settings import Settings

logger = get_logger(__name__)


class ReportDispatcherProtocol(Protocol):
    """Testable interface isolating external report delivery channels."""

    def send(
        self,
        report_date: date,
        subject: str,
        markdown_body: str,
        html_body: str,
    ) -> None:
        """Deliver a daily report."""
        ...


class ConsoleDispatcher:
    """Prints the rendered Markdown report to stdout (used in --dry-run mode)."""

    def send(
        self,
        report_date: date,
        subject: str,
        markdown_body: str,
        html_body: str,
    ) -> None:
        print("=" * 72)
        print(f"[DRY-RUN] {subject}")
        print("=" * 72)
        print(markdown_body)


class EmailDispatcher:
    """SMTP email dispatcher sending multipart plain+HTML daily reports."""

    def __init__(
        self,
        host: str,
        port: int,
        use_tls: bool,
        username: str | None,
        password: str | None,
        email_from: str,
        email_to: str,
    ) -> None:
        self._host = host
        self._port = port
        self._use_tls = use_tls
        self._username = username
        self._password = password
        self._email_from = email_from
        self._email_to = email_to

    def send(
        self,
        report_date: date,
        subject: str,
        markdown_body: str,
        html_body: str,
    ) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self._email_from
        msg["To"] = self._email_to
        msg.set_content(markdown_body)
        msg.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(self._host, self._port, timeout=30) as server:
            if self._use_tls:
                server.starttls()
            if self._username and self._password:
                server.login(self._username, self._password)
            server.send_message(msg)

        logger.info(
            "Daily report dispatched via Email SMTP",
            extra={"context": {"report_date": report_date.isoformat(), "smtp_host": self._host}},
        )


class TelegramDispatcher:
    """Optional Telegram Bot API dispatcher."""

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._bot_token = bot_token
        self._chat_id = chat_id

    def send(
        self,
        report_date: date,
        subject: str,
        markdown_body: str,
        html_body: str,
    ) -> None:
        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        response = httpx.post(
            url,
            json={
                "chat_id": self._chat_id,
                "text": f"{subject}\n\n{markdown_body}"[:4096],
                "disable_web_page_preview": True,
            },
            timeout=20.0,
        )
        response.raise_for_status()
        logger.info(
            "Daily report dispatched via Telegram",
            extra={"context": {"report_date": report_date.isoformat()}},
        )


class CompositeDispatcher:
    """Dispatches a report across multiple configured channels."""

    def __init__(self, dispatchers: list[ReportDispatcherProtocol]) -> None:
        self._dispatchers = dispatchers

    def send(
        self,
        report_date: date,
        subject: str,
        markdown_body: str,
        html_body: str,
    ) -> None:
        for dispatcher in self._dispatchers:
            dispatcher.send(report_date, subject, markdown_body, html_body)


def create_dispatcher(settings: Settings, dry_run: bool = False) -> ReportDispatcherProtocol:
    """Build the appropriate dispatcher according to settings and dry-run flag."""
    if dry_run or settings.report_channel == "none":
        return ConsoleDispatcher()

    channels: list[ReportDispatcherProtocol] = []

    if settings.report_channel in {"email", "both"}:
        if not settings.email_from or not settings.email_to:
            raise ValueError(
                "Configuração SMTP incompleta: defina EMAIL_FROM e EMAIL_TO no arquivo .env."
            )
        channels.append(
            EmailDispatcher(
                host=settings.smtp_host,
                port=settings.smtp_port,
                use_tls=settings.smtp_use_tls,
                username=settings.smtp_username,
                password=settings.smtp_password_value,
                email_from=settings.email_from,
                email_to=settings.email_to,
            )
        )

    if settings.report_channel in {"telegram", "both"}:
        token = settings.telegram_bot_token_value
        if not token or not settings.telegram_chat_id:
            raise ValueError(
                "Configuração Telegram incompleta: defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env."
            )
        channels.append(TelegramDispatcher(bot_token=token, chat_id=settings.telegram_chat_id))

    if len(channels) == 1:
        return channels[0]
    return CompositeDispatcher(channels)
