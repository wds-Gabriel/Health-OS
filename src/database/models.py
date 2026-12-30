"""SQLAlchemy 2.0 ORM models with strict idempotency constraints."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all Personal Health OS ORM models."""


class BodyMetric(Base):
    """Body composition measurements (Chrome Technology scale / Health Connect)."""

    __tablename__ = "body_metrics"
    __table_args__ = (
        UniqueConstraint("source", "recorded_at", name="uq_body_metrics_source_recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    body_fat_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    muscle_mass_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    bmi: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_outlier: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ActivityLog(Base):
    """Daily activity & workout logs (Haylou smartwatch / Health Connect)."""

    __tablename__ = "activity_logs"
    __table_args__ = (
        UniqueConstraint("source", "date", "workout_type", name="uq_activity_logs_source_date_workout"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    steps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_kcal: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    workout_type: Mapped[str] = mapped_column(String(64), nullable=False, default="daily_summary")
    duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class SleepLog(Base):
    """Sleep session records (Haylou smartwatch / Health Connect)."""

    __tablename__ = "sleep_logs"
    __table_args__ = (
        UniqueConstraint("source", "sleep_start", name="uq_sleep_logs_source_sleep_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    sleep_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sleep_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    deep_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class CalendarTasksDaily(Base):
    """Daily aggregated schedule & tasks metrics (Google Calendar & Tasks)."""

    __tablename__ = "calendar_tasks_daily"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    meetings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    busy_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    free_slots_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    tasks_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tasks_pending: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DailyNote(Base):
    """Manual daily subjective notes logged in Streamlit."""

    __tablename__ = "daily_notes"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    energy_score: Mapped[int] = mapped_column(Integer, nullable=False)
    soreness_score: Mapped[int] = mapped_column(Integer, nullable=False)
    free_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DailyReport(Base):
    """Generated daily analytical report and AI classification history."""

    __tablename__ = "daily_reports"
    __table_args__ = (UniqueConstraint("report_date", name="uq_daily_reports_report_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    metrics_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    ai_summary_md: Mapped[str] = mapped_column(Text, nullable=False)
    ai_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class IngestionRun(Base):
    """Structured audit trail for file ingestion runs and parse errors."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detected_source: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rows_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_details_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
