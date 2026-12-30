"""Unit tests for deterministic ETL: 7d rolling averages, outliers, adherence, calendar slots."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.config.settings import Settings
from src.database.repositories import HealthRepository
from src.etl.calendar_metrics import compute_daily_calendar_metrics, sync_calendar_and_tasks
from src.etl.metrics import build_daily_snapshot, compute_metric_trend
from src.etl.outliers import flag_scale_outliers_in_db
from src.ingestion.google.mock_clients import MockCalendarProvider, MockTasksProvider
from src.ingestion.schemas import CalendarEventRecord, TaskRecord


def test_compute_metric_trend_exact_7d_rolling_mean() -> None:
    base = date(2026, 12, 18)
    values = {base + timedelta(days=i): float(80 + i) for i in range(7)}  # 80..86 -> mean 83.0
    trend = compute_metric_trend(values, reference_date=date(2026, 12, 24), window=7, decimals=2)

    assert trend.current == 86.0
    assert trend.rolling_7d_avg == 83.0
    assert trend.delta_vs_7d == 3.0


def test_scale_outlier_detection_flags_hydration_spike_and_excludes_from_rolling_avg(
    repo: HealthRepository,
    test_settings: Settings,
) -> None:
    tz = ZoneInfo("America/Sao_Paulo")
    rows = [
        {
            "recorded_at": datetime(2026, 12, 20, 7, 0, tzinfo=tz),
            "weight_kg": 80.0,
            "body_fat_pct": 19.0,
            "muscle_mass_kg": 36.5,
            "bmi": 25.2,
            "is_outlier": False,
            "source": "chrome_scale",
        },
        {
            # +3.75% within 12h -> must be flagged as outlier (> 2.5%)
            "recorded_at": datetime(2026, 12, 20, 19, 0, tzinfo=tz),
            "weight_kg": 83.0,
            "body_fat_pct": 19.8,
            "muscle_mass_kg": 36.5,
            "bmi": 26.2,
            "is_outlier": False,
            "source": "chrome_scale",
        },
        {
            # Next morning returns to 80.2 -> +0.25% from last valid (80.0) -> NOT outlier
            "recorded_at": datetime(2026, 12, 21, 7, 0, tzinfo=tz),
            "weight_kg": 80.2,
            "body_fat_pct": 19.0,
            "muscle_mass_kg": 36.5,
            "bmi": 25.3,
            "is_outlier": False,
            "source": "chrome_scale",
        },
    ]
    repo.upsert_body_metrics(rows)

    flagged_count = flag_scale_outliers_in_db(repo, threshold_pct=2.5)
    assert flagged_count == 1

    metrics = repo.list_body_metrics()
    assert [m.is_outlier for m in metrics] == [False, True, False]

    snapshot = build_daily_snapshot(repo, reference_date=date(2026, 12, 21), settings=test_settings)
    assert snapshot.scale_outliers_last_7d == 1
    assert snapshot.weight_kg.current == 80.2
    assert snapshot.weight_kg.rolling_7d_avg == pytest.approx(80.1, abs=0.01)


def test_calendar_overlapping_meetings_and_free_slots() -> None:
    tz = ZoneInfo("America/Sao_Paulo")
    day = date(2026, 12, 22)
    events = [
        CalendarEventRecord(
            event_id="e1",
            summary="Standup",
            start=datetime.combine(day, time(9, 0), tzinfo=tz),
            end=datetime.combine(day, time(10, 0), tzinfo=tz),
        ),
        CalendarEventRecord(
            event_id="e2",
            summary="Overlap",
            start=datetime.combine(day, time(9, 30), tzinfo=tz),
            end=datetime.combine(day, time(11, 0), tzinfo=tz),
        ),
        CalendarEventRecord(
            event_id="e3",
            summary="Afternoon",
            start=datetime.combine(day, time(14, 0), tzinfo=tz),
            end=datetime.combine(day, time(15, 0), tzinfo=tz),
        ),
    ]
    tasks = [
        TaskRecord(task_id="t1", title="A", status="completed"),
        TaskRecord(task_id="t2", title="B", status="completed"),
        TaskRecord(task_id="t3", title="C", status="needsAction"),
    ]

    result = compute_daily_calendar_metrics(
        target_date=day,
        events=events,
        tasks=tasks,
        tz=tz,
        workday_start_hour=7,
        workday_end_hour=18,
        min_free_slot_minutes=45,
    )

    assert result["meetings_count"] == 3
    # 09:00-11:00 merged = 120 min + 14:00-15:00 = 60 min -> 180 min total (no double-counting)
    assert result["busy_minutes"] == 180
    assert result["tasks_completed"] == 2
    assert result["tasks_pending"] == 1
    slots = result["free_slots_json"]
    assert [(s["start"], s["end"], s["duration_minutes"]) for s in slots] == [
        ("07:00", "09:00", 120),
        ("11:00", "14:00", 180),
        ("15:00", "18:00", 180),
    ]


def test_sync_calendar_and_tasks_syncs_d_minus_1_to_d_plus_3(
    repo: HealthRepository,
    test_settings: Settings,
) -> None:
    ref = date(2026, 12, 22)
    rows = sync_calendar_and_tasks(
        repository=repo,
        calendar_provider=MockCalendarProvider(),
        tasks_provider=MockTasksProvider(),
        reference_date=ref,
        settings=test_settings,
    )
    assert len(rows) == 5  # D-1, D, D+1, D+2, D+3

    snapshot = build_daily_snapshot(repo, reference_date=ref, settings=test_settings)
    assert snapshot.meetings_count == 4
    assert snapshot.task_completion_rate_pct == 75.0
    assert len(snapshot.upcoming_3d_busy_minutes) == 3
