"""Pydantic v2 schemas for normalized ingestion records and errors."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

DataSource = Literal["health_connect", "haylou", "chrome_scale", "unknown"]


class BodyMetricRecord(BaseModel):
    """Normalized body composition record."""

    recorded_at: datetime
    weight_kg: float = Field(gt=20.0, lt=350.0)
    body_fat_pct: float | None = Field(default=None, ge=2.0, le=75.0)
    muscle_mass_kg: float | None = Field(default=None, ge=5.0, le=150.0)
    bmi: float | None = Field(default=None, ge=10.0, le=80.0)
    is_outlier: bool = False
    source: DataSource


class ActivityLogRecord(BaseModel):
    """Normalized daily activity or workout record."""

    date: date
    steps: int | None = Field(default=None, ge=0, le=200_000)
    active_kcal: float | None = Field(default=None, ge=0.0, le=15_000.0)
    avg_hr: float | None = Field(default=None, ge=30.0, le=240.0)
    workout_type: str = Field(default="daily_summary", min_length=1, max_length=64)
    duration_min: int | None = Field(default=None, ge=0, le=1_440)
    source: DataSource


class SleepLogRecord(BaseModel):
    """Normalized sleep session record."""

    date: date
    sleep_start: datetime
    sleep_end: datetime
    total_minutes: int = Field(gt=0, le=1_440)
    deep_minutes: int | None = Field(default=None, ge=0, le=1_440)
    source: DataSource

    @model_validator(mode="after")
    def validate_times(self) -> SleepLogRecord:
        if self.sleep_end <= self.sleep_start:
            raise ValueError("sleep_end must be after sleep_start")
        if self.deep_minutes is not None and self.deep_minutes > self.total_minutes:
            raise ValueError("deep_minutes cannot exceed total_minutes")
        return self


class CalendarEventRecord(BaseModel):
    """Normalized Google Calendar event."""

    event_id: str
    summary: str = ""
    start: datetime
    end: datetime
    is_all_day: bool = False

    @model_validator(mode="after")
    def validate_bounds(self) -> CalendarEventRecord:
        if self.end < self.start:
            raise ValueError("event end cannot precede start")
        return self


class TaskRecord(BaseModel):
    """Normalized Google Tasks item."""

    task_id: str
    title: str
    status: Literal["needsAction", "completed"]
    due_date: date | None = None
    completed_at: datetime | None = None


class ParseErrorItem(BaseModel):
    """Structured error entry for a skipped row or malformed file."""

    row_index: int | None = None
    field: str | None = None
    reason: str


class ParsedBundle(BaseModel):
    """Output of a parser containing all valid records and structured errors."""

    source: DataSource
    body_metrics: list[BodyMetricRecord] = Field(default_factory=list)
    activity_logs: list[ActivityLogRecord] = Field(default_factory=list)
    sleep_logs: list[SleepLogRecord] = Field(default_factory=list)
    errors: list[ParseErrorItem] = Field(default_factory=list)

    @property
    def total_records(self) -> int:
        return len(self.body_metrics) + len(self.activity_logs) + len(self.sleep_logs)


class IngestionSummary(BaseModel):
    """Summary returned after ingesting a file into the database."""

    file_name: str
    file_hash: str
    detected_source: DataSource
    status: Literal["success", "partial", "failed"]
    rows_processed: int
    rows_skipped: int
    errors: list[ParseErrorItem] = Field(default_factory=list)
