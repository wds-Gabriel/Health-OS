"""Testable protocols isolating Google Calendar and Google Tasks APIs."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from src.ingestion.schemas import CalendarEventRecord, TaskRecord


class CalendarProvider(Protocol):
    """Read-only interface for fetching schedule events."""

    def fetch_events(self, start_date: date, end_date: date) -> list[CalendarEventRecord]:
        """Return calendar events overlapping [start_date, end_date]."""
        ...


class TasksProvider(Protocol):
    """Read-only interface for fetching pending and completed tasks."""

    def fetch_tasks(self, target_date: date) -> list[TaskRecord]:
        """Return tasks relevant to `target_date`."""
        ...
