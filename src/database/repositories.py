"""Idempotent repository methods supporting both PostgreSQL and SQLite upserts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import case, desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.database.models import (
    ActivityLog,
    BodyMetric,
    CalendarTasksDaily,
    DailyNote,
    DailyReport,
    IngestionRun,
    SleepLog,
    utc_now,
)


class HealthRepository:
    """Data-access layer guaranteeing idempotent writes across all tables."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @property
    def _dialect(self) -> str:
        bind = self._session.get_bind()
        return bind.dialect.name

    def _upsert(
        self,
        model: type[Any],
        rows: list[dict[str, Any]],
        conflict_columns: list[str],
        update_columns: list[str],
        coalesce_columns: set[str] | None = None,
        max_columns: set[str] | None = None,
    ) -> int:
        if not rows:
            return 0

        coalesce = coalesce_columns or set()
        keep_max = max_columns or set()

        def _col_expr(excluded: Any, col: str) -> Any:
            exc_col = getattr(excluded, col)
            cur_col = getattr(model, col)
            if col in keep_max:
                return case(
                    (exc_col.is_(None), cur_col),
                    (cur_col.is_(None), exc_col),
                    (exc_col >= cur_col, exc_col),
                    else_=cur_col,
                )
            if col in coalesce:
                return func.coalesce(exc_col, cur_col)
            return exc_col

        if self._dialect == "postgresql":
            pg_stmt = pg_insert(model).values(rows)
            pg_stmt = pg_stmt.on_conflict_do_update(
                index_elements=conflict_columns,
                set_={col: _col_expr(pg_stmt.excluded, col) for col in update_columns},
            )
            self._session.execute(pg_stmt)
        elif self._dialect == "sqlite":
            sqlite_stmt = sqlite_insert(model).values(rows)
            sqlite_stmt = sqlite_stmt.on_conflict_do_update(
                index_elements=conflict_columns,
                set_={col: _col_expr(sqlite_stmt.excluded, col) for col in update_columns},
            )
            self._session.execute(sqlite_stmt)
        else:
            raise ValueError(f"Unsupported SQL dialect for upsert: {self._dialect}")

        self._session.flush()
        return len(rows)

    # ------------------------------------------------------------------
    # Upserts (Idempotent Writes)
    # ------------------------------------------------------------------
    def upsert_body_metrics(self, rows: list[dict[str, Any]]) -> int:
        # Deduplicate within the same batch by unique key (last write wins)
        deduped = {
            (r["source"], r["recorded_at"]): r
            for r in rows
        }
        return self._upsert(
            BodyMetric,
            list(deduped.values()),
            conflict_columns=["source", "recorded_at"],
            update_columns=["weight_kg", "body_fat_pct", "muscle_mass_kg", "bmi", "is_outlier"],
            coalesce_columns={"body_fat_pct", "muscle_mass_kg", "bmi"},
        )

    def upsert_activity_logs(self, rows: list[dict[str, Any]]) -> int:
        deduped = {
            (r["source"], r["date"], r.get("workout_type") or "daily_summary"): {
                **r,
                "workout_type": r.get("workout_type") or "daily_summary",
            }
            for r in rows
        }
        return self._upsert(
            ActivityLog,
            list(deduped.values()),
            conflict_columns=["source", "date", "workout_type"],
            update_columns=["steps", "active_kcal", "avg_hr", "duration_min"],
            coalesce_columns={"avg_hr", "duration_min"},
            max_columns={"steps", "active_kcal"},
        )

    def upsert_sleep_logs(self, rows: list[dict[str, Any]]) -> int:
        deduped = {
            (r["source"], r["sleep_start"]): r
            for r in rows
        }
        return self._upsert(
            SleepLog,
            list(deduped.values()),
            conflict_columns=["source", "sleep_start"],
            update_columns=["date", "sleep_end", "total_minutes", "deep_minutes"],
            coalesce_columns={"deep_minutes"},
        )

    def upsert_calendar_tasks_daily(self, rows: list[dict[str, Any]]) -> int:
        now = utc_now()
        deduped = {
            r["date"]: {**r, "updated_at": now}
            for r in rows
        }
        return self._upsert(
            CalendarTasksDaily,
            list(deduped.values()),
            conflict_columns=["date"],
            update_columns=[
                "meetings_count",
                "busy_minutes",
                "free_slots_json",
                "tasks_completed",
                "tasks_pending",
                "updated_at",
            ],
        )

    def upsert_daily_note(
        self,
        note_date: date,
        energy_score: int,
        soreness_score: int,
        free_text: str,
    ) -> None:
        self._upsert(
            DailyNote,
            [
                {
                    "date": note_date,
                    "energy_score": energy_score,
                    "soreness_score": soreness_score,
                    "free_text": free_text,
                    "updated_at": utc_now(),
                }
            ],
            conflict_columns=["date"],
            update_columns=["energy_score", "soreness_score", "free_text", "updated_at"],
        )

    def upsert_daily_report(
        self,
        report_date: date,
        classification: str,
        metrics_snapshot_json: dict[str, Any],
        ai_summary_md: str,
        ai_payload_json: dict[str, Any],
        sent_at: datetime | None = None,
    ) -> DailyReport:
        existing = self.get_daily_report(report_date)
        preserved_sent_at = sent_at if sent_at is not None else (existing.sent_at if existing else None)
        now = utc_now()
        self._upsert(
            DailyReport,
            [
                {
                    "report_date": report_date,
                    "classification": classification,
                    "metrics_snapshot_json": metrics_snapshot_json,
                    "ai_summary_md": ai_summary_md,
                    "ai_payload_json": ai_payload_json,
                    "sent_at": preserved_sent_at,
                    "created_at": existing.created_at if existing else now,
                    "updated_at": now,
                }
            ],
            conflict_columns=["report_date"],
            update_columns=[
                "classification",
                "metrics_snapshot_json",
                "ai_summary_md",
                "ai_payload_json",
                "sent_at",
                "updated_at",
            ],
        )
        report = self.get_daily_report(report_date)
        assert report is not None
        return report

    def record_ingestion_run(
        self,
        file_name: str,
        file_hash: str,
        detected_source: str,
        status: str,
        rows_processed: int,
        rows_skipped: int,
        error_details: list[dict[str, Any]],
    ) -> IngestionRun:
        run = IngestionRun(
            file_name=file_name,
            file_hash=file_hash,
            detected_source=detected_source,
            status=status,
            rows_processed=rows_processed,
            rows_skipped=rows_skipped,
            error_details_json=error_details,
            processed_at=utc_now(),
        )
        self._session.add(run)
        self._session.flush()
        return run

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def list_body_metrics(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[BodyMetric]:
        stmt = select(BodyMetric).order_by(BodyMetric.recorded_at.asc())
        items = list(self._session.scalars(stmt).all())
        if start_date is not None:
            items = [m for m in items if m.recorded_at.date() >= start_date]
        if end_date is not None:
            items = [m for m in items if m.recorded_at.date() <= end_date]
        return items

    def list_activity_logs(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[ActivityLog]:
        stmt = select(ActivityLog).order_by(ActivityLog.date.asc(), ActivityLog.id.asc())
        if start_date is not None:
            stmt = stmt.where(ActivityLog.date >= start_date)
        if end_date is not None:
            stmt = stmt.where(ActivityLog.date <= end_date)
        return list(self._session.scalars(stmt).all())

    def list_sleep_logs(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[SleepLog]:
        stmt = select(SleepLog).order_by(SleepLog.date.asc(), SleepLog.sleep_start.asc())
        if start_date is not None:
            stmt = stmt.where(SleepLog.date >= start_date)
        if end_date is not None:
            stmt = stmt.where(SleepLog.date <= end_date)
        return list(self._session.scalars(stmt).all())

    def get_calendar_tasks_daily(self, target_date: date) -> CalendarTasksDaily | None:
        return self._session.get(CalendarTasksDaily, target_date)

    def list_calendar_tasks_daily(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[CalendarTasksDaily]:
        stmt = select(CalendarTasksDaily).order_by(CalendarTasksDaily.date.asc())
        if start_date is not None:
            stmt = stmt.where(CalendarTasksDaily.date >= start_date)
        if end_date is not None:
            stmt = stmt.where(CalendarTasksDaily.date <= end_date)
        return list(self._session.scalars(stmt).all())

    def get_daily_note(self, target_date: date) -> DailyNote | None:
        return self._session.get(DailyNote, target_date)

    def list_daily_notes(self, limit: int = 30) -> list[DailyNote]:
        stmt = select(DailyNote).order_by(desc(DailyNote.date)).limit(limit)
        return list(self._session.scalars(stmt).all())

    def get_daily_report(self, report_date: date) -> DailyReport | None:
        stmt = select(DailyReport).where(DailyReport.report_date == report_date)
        return self._session.scalars(stmt).first()

    def list_daily_reports(self, limit: int = 30) -> list[DailyReport]:
        stmt = select(DailyReport).order_by(desc(DailyReport.report_date)).limit(limit)
        return list(self._session.scalars(stmt).all())

    def list_ingestion_runs(self, limit: int = 50) -> list[IngestionRun]:
        stmt = select(IngestionRun).order_by(desc(IngestionRun.processed_at)).limit(limit)
        return list(self._session.scalars(stmt).all())
