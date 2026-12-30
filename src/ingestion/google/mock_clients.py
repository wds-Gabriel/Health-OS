"""Deterministic mock providers for Google Calendar & Tasks (tests & offline dev)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.ingestion.schemas import CalendarEventRecord, TaskRecord


class MockCalendarProvider:
    """Produces deterministic weekday meetings for offline testing and dry-run mode."""

    def __init__(self, timezone: str = "America/Sao_Paulo") -> None:
        self._tz = ZoneInfo(timezone)

    def fetch_events(self, start_date: date, end_date: date) -> list[CalendarEventRecord]:
        events: list[CalendarEventRecord] = []
        cursor = start_date
        while cursor <= end_date:
            if cursor.weekday() < 5:
                slots = [
                    ("Daily Sync", time(9, 0), time(9, 30)),
                    ("Revisão Arquitetura", time(10, 30), time(12, 0)),
                    ("1:1 / Planejamento", time(14, 0), time(15, 30)),
                    ("Alinhamento Produto", time(16, 0), time(17, 0)),
                ]
                for idx, (title, start_t, end_t) in enumerate(slots, start=1):
                    events.append(
                        CalendarEventRecord(
                            event_id=f"mock-{cursor.isoformat()}-{idx}",
                            summary=title,
                            start=datetime.combine(cursor, start_t, tzinfo=self._tz),
                            end=datetime.combine(cursor, end_t, tzinfo=self._tz),
                        )
                    )
            cursor += timedelta(days=1)
        return events


class MockTasksProvider:
    """Produces deterministic tasks for offline testing and dry-run mode."""

    def __init__(self, timezone: str = "America/Sao_Paulo") -> None:
        self._tz = ZoneInfo(timezone)

    def fetch_tasks(self, target_date: date) -> list[TaskRecord]:
        done_ts = datetime.combine(target_date, time(11, 0), tzinfo=self._tz)
        return [
            TaskRecord(
                task_id=f"t-{target_date}-1",
                title="Revisar métricas da semana",
                status="completed",
                due_date=target_date,
                completed_at=done_ts,
            ),
            TaskRecord(
                task_id=f"t-{target_date}-2",
                title="Preparar refeições pós-treino",
                status="completed",
                due_date=target_date,
                completed_at=done_ts,
            ),
            TaskRecord(
                task_id=f"t-{target_date}-3",
                title="Hidratação 3L",
                status="completed",
                due_date=target_date,
                completed_at=done_ts,
            ),
            TaskRecord(
                task_id=f"t-{target_date}-4",
                title="Organizar agenda de amanhã",
                status="needsAction",
                due_date=target_date,
            ),
        ]
