"""Initial Personal Health OS MVP schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "body_metrics",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("weight_kg", sa.Float(), nullable=False),
        sa.Column("body_fat_pct", sa.Float(), nullable=True),
        sa.Column("muscle_mass_kg", sa.Float(), nullable=True),
        sa.Column("bmi", sa.Float(), nullable=True),
        sa.Column("is_outlier", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "recorded_at", name="uq_body_metrics_source_recorded_at"),
    )
    op.create_index("ix_body_metrics_recorded_at", "body_metrics", ["recorded_at"])

    op.create_table(
        "activity_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("steps", sa.Integer(), nullable=True),
        sa.Column("active_kcal", sa.Float(), nullable=True),
        sa.Column("avg_hr", sa.Float(), nullable=True),
        sa.Column("workout_type", sa.String(length=64), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "date", "workout_type", name="uq_activity_logs_source_date_workout"),
    )
    op.create_index("ix_activity_logs_date", "activity_logs", ["date"])

    op.create_table(
        "sleep_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("sleep_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sleep_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("total_minutes", sa.Integer(), nullable=False),
        sa.Column("deep_minutes", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "sleep_start", name="uq_sleep_logs_source_sleep_start"),
    )
    op.create_index("ix_sleep_logs_date", "sleep_logs", ["date"])

    op.create_table(
        "calendar_tasks_daily",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("meetings_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("busy_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("free_slots_json", sa.JSON(), nullable=False),
        sa.Column("tasks_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tasks_pending", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("date"),
    )

    op.create_table(
        "daily_notes",
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("energy_score", sa.Integer(), nullable=False),
        sa.Column("soreness_score", sa.Integer(), nullable=False),
        sa.Column("free_text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("date"),
    )

    op.create_table(
        "daily_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("classification", sa.String(length=32), nullable=False),
        sa.Column("metrics_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("ai_summary_md", sa.Text(), nullable=False),
        sa.Column("ai_payload_json", sa.JSON(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_date", name="uq_daily_reports_report_date"),
    )
    op.create_index("ix_daily_reports_report_date", "daily_reports", ["report_date"])

    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("detected_source", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("rows_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_details_json", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ingestion_runs_file_hash", "ingestion_runs", ["file_hash"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_runs_file_hash", table_name="ingestion_runs")
    op.drop_table("ingestion_runs")
    op.drop_index("ix_daily_reports_report_date", table_name="daily_reports")
    op.drop_table("daily_reports")
    op.drop_table("daily_notes")
    op.drop_table("calendar_tasks_daily")
    op.drop_index("ix_sleep_logs_date", table_name="sleep_logs")
    op.drop_table("sleep_logs")
    op.drop_index("ix_activity_logs_date", table_name="activity_logs")
    op.drop_table("activity_logs")
    op.drop_index("ix_body_metrics_recorded_at", table_name="body_metrics")
    op.drop_table("body_metrics")
