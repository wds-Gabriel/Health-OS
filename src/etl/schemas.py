"""Pydantic v2 schemas for deterministic ETL outputs passed to AI and UI."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class FreeSlot(BaseModel):
    """A free window in the user's daily calendar suitable for workouts."""

    start: str  # "HH:MM"
    end: str  # "HH:MM"
    duration_minutes: int = Field(ge=1)


class MetricTrend(BaseModel):
    """Current daily metric compared against its 7-day rolling mean."""

    current: float | None = None
    rolling_7d_avg: float | None = None
    delta_vs_7d: float | None = None


class DailyMetricsSnapshot(BaseModel):
    """Validated, 100% deterministically computed daily snapshot (RNF01)."""

    reference_date: date
    weight_kg: MetricTrend = Field(default_factory=MetricTrend)
    body_fat_pct: MetricTrend = Field(default_factory=MetricTrend)
    steps: MetricTrend = Field(default_factory=MetricTrend)
    sleep_hours: MetricTrend = Field(default_factory=MetricTrend)
    scale_outlier_detected: bool = False
    scale_outliers_last_7d: int = Field(default=0, ge=0)
    weekly_workouts_completed: int = Field(default=0, ge=0)
    weekly_workout_goal: int = Field(default=4, ge=1)
    weekly_adherence_pct: float = Field(default=0.0, ge=0.0)
    meetings_count: int = Field(default=0, ge=0)
    busy_minutes: int = Field(default=0, ge=0)
    free_slots: list[FreeSlot] = Field(default_factory=list)
    upcoming_3d_busy_minutes: dict[str, int] = Field(default_factory=dict)
    tasks_completed: int = Field(default=0, ge=0)
    tasks_pending: int = Field(default=0, ge=0)
    task_completion_rate_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    energy_score: int | None = Field(default=None, ge=1, le=5)
    soreness_score: int | None = Field(default=None, ge=0, le=10)
    daily_note_excerpt: str | None = None
