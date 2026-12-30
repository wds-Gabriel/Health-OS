"""Setup & connectivity verification CLI (`python -m src.reporting.check_setup`)."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from src.ai.service import GeminiAnalyzer
from src.config.logging import configure_logging
from src.config.settings import Settings, get_settings
from src.etl.schemas import DailyMetricsSnapshot
from src.ingestion.google.calendar_client import GoogleCalendarClient
from src.ingestion.google.tasks_client import GoogleTasksClient
from src.ingestion.pipeline import list_inbox_files
from src.reporting.dispatchers import EmailDispatcher

CheckStatus = Literal["ok", "missing", "error"]


class CheckItem(BaseModel):
    """Single setup diagnostic result."""

    component: str
    status: CheckStatus
    detail: str


def run_setup_checks(
    settings: Settings,
    live: bool = False,
    send_test_email: bool = False,
) -> list[CheckItem]:
    """Validate local environment, Gemini API, Google OAuth, and Email SMTP configuration."""
    results: list[CheckItem] = []

    # 1) Inbox & Processed directories
    if settings.inbox_dir.exists():
        pending = list_inbox_files(settings.inbox_dir, settings.processed_dir)
        results.append(
            CheckItem(
                component="INBOX_DIR",
                status="ok",
                detail=f"{settings.inbox_dir} ({len(pending)} arquivo(s) CSV/JSON pendente(s))",
            )
        )
    else:
        results.append(
            CheckItem(
                component="INBOX_DIR",
                status="missing",
                detail=f"Pasta não encontrada: {settings.inbox_dir}",
            )
        )

    # 2) Gemini API
    api_key = settings.gemini_api_key_value
    if not api_key:
        results.append(
            CheckItem(
                component="Gemini API",
                status="missing",
                detail="GEMINI_API_KEY não configurada no .env (usando analisador offline).",
            )
        )
    elif live:
        try:
            today = datetime.now(settings.tzinfo).date()
            analyzer = GeminiAnalyzer(api_key=api_key, model=settings.gemini_model)
            analysis = analyzer.analyze(DailyMetricsSnapshot(reference_date=today))
            results.append(
                CheckItem(
                    component="Gemini API",
                    status="ok",
                    detail=(
                        f"Conexão live OK com `{settings.gemini_model}` "
                        f"(classificação teste: {analysis.day_classification.value})."
                    ),
                )
            )
        except Exception as exc:
            results.append(
                CheckItem(
                    component="Gemini API",
                    status="error",
                    detail=f"Falha ao chamar Gemini API ({settings.gemini_model}): {exc}",
                )
            )
    else:
        results.append(
            CheckItem(
                component="Gemini API",
                status="ok",
                detail=f"GEMINI_API_KEY presente (modelo: `{settings.gemini_model}`). Use --live para testar.",
            )
        )

    # 3) Google Calendar & Tasks OAuth 2.0
    has_creds = settings.google_credentials_path.exists()
    has_token = settings.google_token_path.exists()
    if not has_creds and not has_token:
        results.append(
            CheckItem(
                component="Google Calendar/Tasks",
                status="missing",
                detail=(
                    f"`{settings.google_credentials_path}` e `{settings.google_token_path}` ausentes. "
                    "Salve `credentials.json` na raiz e execute `python -m src.ingestion.google.auth`."
                ),
            )
        )
    elif not has_token:
        results.append(
            CheckItem(
                component="Google Calendar/Tasks",
                status="missing",
                detail=(
                    f"`{settings.google_credentials_path}` encontrado, falta gerar `{settings.google_token_path}`. "
                    "Execute `python -m src.ingestion.google.auth`."
                ),
            )
        )
    elif live:
        try:
            today = datetime.now(settings.tzinfo).date()
            cal = GoogleCalendarClient(
                credentials_path=settings.google_credentials_path,
                token_path=settings.google_token_path,
                timezone=settings.timezone,
            )
            tsk = GoogleTasksClient(
                credentials_path=settings.google_credentials_path,
                token_path=settings.google_token_path,
                timezone=settings.timezone,
            )
            events = cal.fetch_events(today - timedelta(days=1), today + timedelta(days=3))
            tasks = tsk.fetch_tasks(today)
            results.append(
                CheckItem(
                    component="Google Calendar/Tasks",
                    status="ok",
                    detail=f"OAuth live OK: {len(events)} evento(s) (D-1..D+3) e {len(tasks)} tarefa(s).",
                )
            )
        except Exception as exc:
            results.append(
                CheckItem(
                    component="Google Calendar/Tasks",
                    status="error",
                    detail=f"Erro ao sincronizar Google APIs: {exc}",
                )
            )
    else:
        results.append(
            CheckItem(
                component="Google Calendar/Tasks",
                status="ok",
                detail=f"`{settings.google_token_path}` encontrado. Use --live para testar leitura.",
            )
        )

    # 4) Email SMTP
    smtp_ready = bool(
        settings.smtp_host
        and settings.smtp_username
        and settings.smtp_password_value
        and settings.email_from
        and settings.email_to
    )
    if not smtp_ready:
        results.append(
            CheckItem(
                component="Email SMTP",
                status="missing",
                detail="Preencha SMTP_USERNAME, SMTP_PASSWORD, EMAIL_FROM e EMAIL_TO no .env.",
            )
        )
    elif send_test_email:
        try:
            assert settings.email_from is not None and settings.email_to is not None
            dispatcher = EmailDispatcher(
                host=settings.smtp_host,
                port=settings.smtp_port,
                use_tls=settings.smtp_use_tls,
                username=settings.smtp_username,
                password=settings.smtp_password_value,
                email_from=settings.email_from,
                email_to=settings.email_to,
            )
            today = datetime.now(settings.tzinfo).date()
            dispatcher.send(
                report_date=today,
                subject="[Personal Health OS] Teste de Conexão SMTP",
                markdown_body="Conexão SMTP do Personal Health OS validada com sucesso!",
                html_body="<p><strong>Personal Health OS:</strong> conexão SMTP validada com sucesso!</p>",
            )
            results.append(
                CheckItem(
                    component="Email SMTP",
                    status="ok",
                    detail=f"E-mail de teste enviado para {settings.email_to} via {settings.smtp_host}:{settings.smtp_port}.",
                )
            )
        except Exception as exc:
            results.append(
                CheckItem(
                    component="Email SMTP",
                    status="error",
                    detail=f"Falha no envio SMTP: {exc}",
                )
            )
    else:
        results.append(
            CheckItem(
                component="Email SMTP",
                status="ok",
                detail=(
                    f"Configurado ({settings.smtp_host}:{settings.smtp_port} → {settings.email_to}). "
                    "Use --send-test-email para enviar um teste."
                ),
            )
        )

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verifica a configuração do Personal Health OS (Inbox, Gemini, Google OAuth e SMTP)."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Realiza chamadas reais de validação na Gemini API e Google Calendar/Tasks.",
    )
    parser.add_argument(
        "--send-test-email",
        action="store_true",
        help="Envia um e-mail de teste usando as credenciais SMTP do .env.",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    items = run_setup_checks(
        settings=settings,
        live=args.live,
        send_test_email=args.send_test_email,
    )

    icons = {"ok": "[OK]     ", "missing": "[PENDENTE]", "error": "[ERRO]   "}
    print("=" * 72)
    print("Personal Health OS — Diagnóstico de Integrações")
    print("=" * 72)
    for item in items:
        print(f"{icons[item.status]} {item.component}: {item.detail}")
    print("=" * 72)


if __name__ == "__main__":
    main()
