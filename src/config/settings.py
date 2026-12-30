"""Application settings validated via Pydantic v2."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized, type-safe application configuration loaded from `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Database (SQLite local por padrão; pronto para migração futura ao PostgreSQL)
    database_url: str = Field(
        default="sqlite:///./data/health_os.db",
        description="SQLAlchemy database URL (SQLite default or PostgreSQL).",
    )

    # Google Gemini API
    gemini_api_key: SecretStr | None = Field(default=None)
    gemini_model: str = Field(default="gemini-helium")

    # Google Workspace OAuth 2.0 (read-only)
    google_credentials_path: Path = Field(default=Path("credentials.json"))
    google_token_path: Path = Field(default=Path("token.json"))

    # Schedule & Routine Preferences
    timezone: str = Field(default="America/Sao_Paulo")
    daily_job_hour: int = Field(default=7, ge=0, le=23)
    daily_job_minute: int = Field(default=0, ge=0, le=59)
    weekly_workout_goal: int = Field(default=4, ge=1, le=21)
    workday_start_hour: int = Field(default=7, ge=0, le=23)
    workday_end_hour: int = Field(default=22, ge=1, le=24)
    min_free_slot_minutes: int = Field(default=45, ge=15, le=240)
    scale_outlier_threshold_pct: float = Field(default=2.5, gt=0.0, le=20.0)

    # Ingestion Directories (lidos do .env via pathlib.Path; suporta Google Drive no Windows)
    inbox_dir: Path = Field(
        default=Path("data/inbox"),
        description="Diretório monitorado para novos arquivos CSV/JSON (ex.: G:\\Meu Drive\\HealthOS\\inbox).",
    )
    processed_dir: Path = Field(
        default=Path("data/processed"),
        description="Diretório de destino para arquivos já processados (ex.: G:\\Meu Drive\\HealthOS\\processed).",
    )

    # Dashboard
    dashboard_base_url: str = Field(default="http://localhost:8501")

    # Reporting / Dispatch
    report_channel: Literal["none", "email", "telegram", "both"] = Field(default="email")
    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_use_tls: bool = Field(default=True)
    smtp_username: str | None = Field(default=None)
    smtp_password: SecretStr | None = Field(default=None)
    email_from: str | None = Field(default=None)
    email_to: str | None = Field(default=None)

    telegram_bot_token: SecretStr | None = Field(default=None)
    telegram_chat_id: str | None = Field(default=None)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")

    @field_validator("inbox_dir", "processed_dir", mode="before")
    @classmethod
    def normalize_windows_path(cls, value: Any) -> Path:
        """Accept raw Windows/Google Drive paths from `.env` (spaces, accents, optional quotes)."""
        if isinstance(value, Path):
            return value.expanduser()
        raw = str(value).strip().strip('"').strip("'")
        expanded = os.path.expandvars(raw)
        return Path(expanded).expanduser()

    @field_validator("database_url")
    @classmethod
    def normalize_postgres_driver(cls, value: str) -> str:
        """Ensure PostgreSQL URLs default to psycopg v3 when no explicit driver is set."""
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        """Validate IANA timezone string."""
        ZoneInfo(value)
        return value

    @property
    def tzinfo(self) -> ZoneInfo:
        """Return ZoneInfo object for the configured timezone."""
        return ZoneInfo(self.timezone)

    @property
    def gemini_api_key_value(self) -> str | None:
        if self.gemini_api_key is None:
            return None
        val = self.gemini_api_key.get_secret_value().strip()
        return val or None

    @property
    def smtp_password_value(self) -> str | None:
        if self.smtp_password is None:
            return None
        val = self.smtp_password.get_secret_value().strip()
        return val or None

    @property
    def telegram_bot_token_value(self) -> str | None:
        if self.telegram_bot_token is None:
            return None
        val = self.telegram_bot_token.get_secret_value().strip()
        return val or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
