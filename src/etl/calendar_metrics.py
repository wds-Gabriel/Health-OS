"""Deterministic calendar busy-time, free-slot extraction, and tasks aggregation (RF02)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.config.settings import Settings
from src.database.repositories import HealthRepository
from src.etl.schemas import FreeSlot
from src.ingestion.google.interfaces import CalendarProvider, TasksProvider
from src.ingestion.schemas import CalendarEventRecord, TaskRecord


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda pair: pair[0])
    merged: list[tuple[datetime, datetime]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def compute_daily_calendar_metrics(
    target_date: date,
    events: list[CalendarEventRecord],
    tasks: list[TaskRecord],
    tz: ZoneInfo,
    workday_start_hour: int = 7,
    workday_end_hour: int = 22,
    min_free_slot_minutes: int = 45,
) -> dict[str, Any]:
    """Calculate meetings count, merged busy minutes, free workout slots, and task counts."""
    day_start = datetime.combine(target_date, time(workday_start_hour, 0), tzinfo=tz)
    if workday_end_hour >= 24:
        day_end = datetime.combine(target_date + timedelta(days=1), time(0, 0), tzinfo=tz)
    else:
        day_end = datetime.combine(target_date, time(workday_end_hour, 0), tzinfo=tz)

    clipped_intervals: list[tuple[datetime, datetime]] = []
    meetings_count = 0

    for event in events:
        if event.is_all_day:
            continue
        ev_start = event.start.astimezone(tz)
        ev_end = event.end.astimezone(tz)
        if ev_end <= day_start or ev_start >= day_end:
            continue
        meetings_count += 1
        clipped_intervals.append((max(ev_start, day_start), min(ev_end, day_end)))

    merged_busy = _merge_intervals(clipped_intervals)
    busy_minutes = sum(int((end - start).total_seconds() // 60) for start, end in merged_busy)

    # Compute complement free slots inside [day_start, day_end]
    free_slots: list[FreeSlot] = []
    cursor = day_start
    for busy_start, busy_end in merged_busy:
        gap_min = int((busy_start - cursor).total_seconds() // 60)
        if gap_min >= min_free_slot_minutes:
            free_slots.append(
                FreeSlot(
                    start=cursor.strftime("%H:%M"),
                    end=busy_start.strftime("%H:%M"),
                    duration_minutes=gap_min,
                )
            )
        cursor = max(cursor, busy_end)

    trailing_gap = int((day_end - cursor).total_seconds() // 60)
    if trailing_gap >= min_free_slot_minutes:
        free_slots.append(
            FreeSlot(
                start=cursor.strftime("%H:%M"),
                end=day_end.strftime("%H:%M"),
                duration_minutes=trailing_gap,
            )
        )

    tasks_completed = sum(1 for t in tasks if t.status == "completed")
    tasks_pending = sum(1 for t in tasks if t.status != "completed")

    return {
        "date": target_date,
        "meetings_count": meetings_count,
        "busy_minutes": busy_minutes,
        "free_slots_json": [slot.model_dump() for slot in free_slots],
        "tasks_completed": tasks_completed,
        "tasks_pending": tasks_pending,
    }


def sync_calendar_and_tasks(
    repository: HealthRepository,
    calendar_provider: CalendarProvider,
    tasks_provider: TasksProvider,
    reference_date: date,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Sync D-1 through D+3 from Google Calendar & Tasks and upsert into database (RF02)."""
    tz = settings.tzinfo
    start_date = reference_date - timedelta(days=1)
    end_date = reference_date + timedelta(days=3)

    events = calendar_provider.fetch_events(start_date=start_date, end_date=end_date)

    rows: list[dict[str, Any]] = []
    cursor = start_date
    while cursor <= end_date:
        day_tasks = tasks_provider.fetch_tasks(target_date=cursor) if cursor <= reference_date else []
        rows.append(
            compute_daily_calendar_metrics(
                target_date=cursor,
                events=events,
                tasks=day_tasks,
                tz=tz,
                workday_start_hour=settings.workday_start_hour,
                workday_end_hour=settings.workday_end_hour,
                min_free_slot_minutes=settings.min_free_slot_minutes,
            )
        )
        cursor += timedelta(days=1)

    repository.upsert_calendar_tasks_daily(rows)
    return rows
