"""Google OAuth 2.0 read-only credentials helper (RNF02)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

READONLY_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/tasks.readonly",
]


def load_google_credentials(
    credentials_path: Path,
    token_path: Path,
    interactive: bool = False,
) -> Any:
    """Load, refresh, or (if interactive) authorize OAuth 2.0 read-only credentials."""
    creds: Credentials | None = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), READONLY_SCOPES)

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    if creds and creds.valid:
        return creds

    if not interactive:
        raise FileNotFoundError(
            f"Token OAuth válido não encontrado em '{token_path}'. "
            "Execute a autenticação interativa ou use o modo mock/skip-google."
        )

    if not credentials_path.exists():
        raise FileNotFoundError(
            f"Arquivo OAuth '{credentials_path}' não encontrado. "
            "Baixe o OAuth Client ID do Google Cloud Console e salve localmente (gitignored)."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), READONLY_SCOPES)
    creds = flow.run_local_server(port=0)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def main() -> None:
    """Interactive CLI to authorize Google Calendar & Tasks read-only OAuth 2.0."""
    from src.config.logging import configure_logging
    from src.config.settings import get_settings

    settings = get_settings()
    configure_logging(settings.log_level)

    print(f"Iniciando autenticação OAuth 2.0 (escopos read-only: {', '.join(READONLY_SCOPES)})...")
    print(f"- credentials.json esperado em: {settings.google_credentials_path.resolve()}")
    print(f"- token.json será salvo em:     {settings.google_token_path.resolve()}")

    try:
        load_google_credentials(
            credentials_path=settings.google_credentials_path,
            token_path=settings.google_token_path,
            interactive=True,
        )
    except FileNotFoundError as exc:
        print(f"\n[ERRO] {exc}")
        raise SystemExit(1) from exc

    print("\n[OK] Autenticação concluída! `token.json` gerado com sucesso.")


if __name__ == "__main__":
    main()
