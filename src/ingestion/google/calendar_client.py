"""Google Calendar read-only API adapter."""

from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build

from src.ingestion.google.auth import load_google_credentials
from src.ingestion.parsers.base import parse_datetime_flexible
from src.ingestion.schemas import CalendarEventRecord


class GoogleCalendarClient:
    """Fetches events from the user's primary Google Calendar (read-only)."""

    def __init__(
        self,
        credentials_path: Path,
        token_path: Path,
        timezone: str = "America/Sao_Paulo",
        calendar_id: str = "primary",
        service: Any | None = None,
    ) -> None:
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._tz = ZoneInfo(timezone)
        self._calendar_id = calendar_id
        self._service = service

    def _get_service(self) -> Any:
        if self._service is None:
            creds = load_google_credentials(self._credentials_path, self._token_path)
            self._service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def fetch_events(self, start_date: date, end_date: date) -> list[CalendarEventRecord]:
        service = self._get_service()
        time_min = datetime.combine(start_date, time(0, 0, 0), tzinfo=self._tz).isoformat()
        time_max = datetime.combine(end_date, time(23, 59, 59), tzinfo=self._tz).isoformat()

        response = (
            service.events()
            .list(
                calendarId=self._calendar_id,
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )

        events: list[CalendarEventRecord] = []
        for item in response.get("items", []):
            if item.get("status") == "cancelled":
                continue
            start_obj = item.get("start", {})
            end_obj = item.get("end", {})
            is_all_day = "date" in start_obj and "dateTime" not in start_obj

            start_dt = parse_datetime_flexible(
                start_obj.get("dateTime") or start_obj.get("date"),
                self._tz,
            )
            end_dt = parse_datetime_flexible(
                end_obj.get("dateTime") or end_obj.get("date"),
                self._tz,
            )
            if start_dt is None or end_dt is None:
                continue

            events.append(
                CalendarEventRecord(
                    event_id=str(item.get("id", "")),
                    summary=str(item.get("summary", "")),
                    start=start_dt.astimezone(self._tz),
                    end=end_dt.astimezone(self._tz),
                    is_all_day=is_all_day,
                )
            )
        return events
