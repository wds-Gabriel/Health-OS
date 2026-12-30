"""Google Tasks read-only API adapter."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build

from src.ingestion.google.auth import load_google_credentials
from src.ingestion.parsers.base import parse_date_flexible, parse_datetime_flexible
from src.ingestion.schemas import TaskRecord


class GoogleTasksClient:
    """Fetches pending and completed tasks from Google Tasks (read-only)."""

    def __init__(
        self,
        credentials_path: Path,
        token_path: Path,
        timezone: str = "America/Sao_Paulo",
        tasklist_id: str = "@default",
        service: Any | None = None,
    ) -> None:
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._tz = ZoneInfo(timezone)
        self._tasklist_id = tasklist_id
        self._service = service

    def _get_service(self) -> Any:
        if self._service is None:
            creds = load_google_credentials(self._credentials_path, self._token_path)
            self._service = build("tasks", "v1", credentials=creds, cache_discovery=False)
        return self._service

    def fetch_tasks(self, target_date: date) -> list[TaskRecord]:
        service = self._get_service()
        response = (
            service.tasks()
            .list(
                tasklist=self._tasklist_id,
                showCompleted=True,
                showHidden=True,
                maxResults=100,
            )
            .execute()
        )

        tasks: list[TaskRecord] = []
        for item in response.get("items", []):
            raw_status = item.get("status", "needsAction")
            status: Literal["needsAction", "completed"] = (
                "completed" if raw_status == "completed" else "needsAction"
            )
            due_date = parse_date_flexible(item.get("due"), self._tz)
            completed_at = parse_datetime_flexible(item.get("completed"), self._tz)

            # Include pending tasks due on/before target_date (or undated) and tasks completed on target_date
            if status == "completed":
                if completed_at is not None and completed_at.astimezone(self._tz).date() != target_date:
                    continue
            elif due_date is not None and due_date > target_date:
                continue

            tasks.append(
                TaskRecord(
                    task_id=str(item.get("id", "")),
                    title=str(item.get("title", "")),
                    status=status,
                    due_date=due_date,
                    completed_at=completed_at,
                )
            )
        return tasks
