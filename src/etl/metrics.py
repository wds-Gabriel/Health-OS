"""Deterministic pandas-based rolling averages and daily snapshot builder (RF03 / RNF01)."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from src.config.settings import Settings
from src.database.repositories import HealthRepository
from src.etl.outliers import flag_scale_outliers_in_db
from src.etl.schemas import DailyMetricsSnapshot, FreeSlot, MetricTrend


def compute_metric_trend(
    values_by_date: dict[date, float],
    reference_date: date,
    window: int = 7,
    decimals: int = 2,
) -> MetricTrend:
    """Compute current value, 7-day rolling mean, and delta deterministically via pandas."""
    filtered = {d: float(v) for d, v in values_by_date.items() if d <= reference_date}
    if not filtered:
        return MetricTrend()

    series = pd.Series(filtered).sort_index()
    rolling = series.rolling(window=window, min_periods=1).mean()

    latest_date = series.index[-1]
    current_val: float | None = (
        round(float(series.loc[reference_date]), decimals)
        if reference_date in series.index
        else round(float(series.loc[latest_date]), decimals)
    )

    # Use rolling mean over observations within [reference_date - 6d, reference_date]
    window_start = reference_date - timedelta(days=window - 1)
    recent = series[series.index >= window_start]
    if not recent.empty:
        avg_7d = round(float(recent.mean()), decimals)
    else:
        avg_7d = round(float(rolling.iloc[-1]), decimals)

    delta = round(current_val - avg_7d, decimals) if current_val is not None else None
    return MetricTrend(current=current_val, rolling_7d_avg=avg_7d, delta_vs_7d=delta)


def build_daily_snapshot(
    repository: HealthRepository,
    reference_date: date,
    settings: Settings,
) -> DailyMetricsSnapshot:
    """Run outlier detection and assemble the validated DailyMetricsSnapshot for `reference_date`."""
    flag_scale_outliers_in_db(
        repository=repository,
        threshold_pct=settings.scale_outlier_threshold_pct,
    )

    lookback_start = reference_date - timedelta(days=30)
    week_start = reference_date - timedelta(days=6)

    body_records = repository.list_body_metrics(start_date=lookback_start, end_date=reference_date)
    activity_records = repository.list_activity_logs(start_date=lookback_start, end_date=reference_date)
    sleep_records = repository.list_sleep_logs(start_date=lookback_start, end_date=reference_date)

    # Body composition: exclude outliers from rolling averages
    weight_by_date: dict[date, float] = {}
    bf_by_date: dict[date, float] = {}
    scale_outlier_today = False
    scale_outliers_7d = 0

    for item in body_records:
        rec_date = item.recorded_at.astimezone(settings.tzinfo).date() if item.recorded_at.tzinfo else item.recorded_at.date()
        if item.is_outlier:
            if rec_date == reference_date:
                scale_outlier_today = True
            if rec_date >= week_start:
                scale_outliers_7d += 1
            continue
        weight_by_date[rec_date] = item.weight_kg
        if item.body_fat_pct is not None:
            bf_by_date[rec_date] = item.body_fat_pct

    # Steps (max per day across sources to avoid double-counting) & weekly workouts
    steps_by_date: dict[date, float] = {}
    workout_days_sessions: set[tuple[date, str]] = set()
    for act in activity_records:
        if act.steps is not None:
            steps_by_date[act.date] = max(steps_by_date.get(act.date, 0.0), float(act.steps))
        if act.date >= week_start and act.workout_type != "daily_summary":
            workout_days_sessions.add((act.date, act.workout_type))

    # Sleep hours per date
    sleep_hours_by_date: dict[date, float] = {}
    for slp in sleep_records:
        sleep_hours_by_date[slp.date] = sleep_hours_by_date.get(slp.date, 0.0) + (
            slp.total_minutes / 60.0
        )

    weight_trend = compute_metric_trend(weight_by_date, reference_date, decimals=2)
    bf_trend = compute_metric_trend(bf_by_date, reference_date, decimals=2)
    steps_trend = compute_metric_trend(steps_by_date, reference_date, decimals=0)
    sleep_trend = compute_metric_trend(sleep_hours_by_date, reference_date, decimals=2)

    weekly_workouts = len(workout_days_sessions)
    weekly_adherence_pct = round(
        (weekly_workouts / settings.weekly_workout_goal) * 100.0,
        1,
    )

    # Calendar & tasks (D and D+1..D+3)
    cal_today = repository.get_calendar_tasks_daily(reference_date)
    meetings_count = cal_today.meetings_count if cal_today else 0
    busy_minutes = cal_today.busy_minutes if cal_today else 0
    free_slots = (
        [FreeSlot.model_validate(s) for s in cal_today.free_slots_json]
        if cal_today and cal_today.free_slots_json
        else []
    )
    tasks_completed = cal_today.tasks_completed if cal_today else 0
    tasks_pending = cal_today.tasks_pending if cal_today else 0
    total_tasks = tasks_completed + tasks_pending
    task_completion_rate_pct = (
        round((tasks_completed / total_tasks) * 100.0, 1) if total_tasks > 0 else None
    )

    upcoming_rows = repository.list_calendar_tasks_daily(
        start_date=reference_date + timedelta(days=1),
        end_date=reference_date + timedelta(days=3),
    )
    upcoming_3d_busy = {row.date.isoformat(): row.busy_minutes for row in upcoming_rows}

    # Manual daily note
    note = repository.get_daily_note(reference_date)
    energy_score = note.energy_score if note else None
    soreness_score = note.soreness_score if note else None
    note_excerpt = (note.free_text[:300].strip() or None) if note and note.free_text else None

    return DailyMetricsSnapshot(
        reference_date=reference_date,
        weight_kg=weight_trend,
        body_fat_pct=bf_trend,
        steps=steps_trend,
        sleep_hours=sleep_trend,
        scale_outlier_detected=scale_outlier_today,
        scale_outliers_last_7d=scale_outliers_7d,
        weekly_workouts_completed=weekly_workouts,
        weekly_workout_goal=settings.weekly_workout_goal,
        weekly_adherence_pct=weekly_adherence_pct,
        meetings_count=meetings_count,
        busy_minutes=busy_minutes,
        free_slots=free_slots,
        upcoming_3d_busy_minutes=upcoming_3d_busy,
        tasks_completed=tasks_completed,
        tasks_pending=tasks_pending,
        task_completion_rate_pct=task_completion_rate_pct,
        energy_score=energy_score,
        soreness_score=soreness_score,
        daily_note_excerpt=note_excerpt,
    )


def build_timeseries_dataframes(
    repository: HealthRepository,
    settings: Settings,
    days: int = 30,
    end_date: date | None = None,
) -> dict[str, pd.DataFrame]:
    """Build clean pandas DataFrames with 7-day rolling means for Streamlit Plotly charts."""
    flag_scale_outliers_in_db(repository, threshold_pct=settings.scale_outlier_threshold_pct)
    target_end = end_date or date.today()
    start_day = target_end - timedelta(days=days - 1)

    body = repository.list_body_metrics(start_date=start_day, end_date=target_end)
    activity = repository.list_activity_logs(start_date=start_day, end_date=target_end)
    sleep = repository.list_sleep_logs(start_date=start_day, end_date=target_end)

    body_df = pd.DataFrame(
        [
            {
                "recorded_at": b.recorded_at,
                "date": b.recorded_at.astimezone(settings.tzinfo).date() if b.recorded_at.tzinfo else b.recorded_at.date(),
                "weight_kg": b.weight_kg,
                "body_fat_pct": b.body_fat_pct,
                "muscle_mass_kg": b.muscle_mass_kg,
                "bmi": b.bmi,
                "is_outlier": b.is_outlier,
                "source": b.source,
            }
            for b in body
        ]
    )
    if not body_df.empty:
        valid_mask = ~body_df["is_outlier"]
        body_df["weight_7d_avg"] = pd.NA
        body_df.loc[valid_mask, "weight_7d_avg"] = (
            body_df.loc[valid_mask, "weight_kg"].rolling(window=7, min_periods=1).mean().round(2)
        )

    act_df = pd.DataFrame(
        [
            {
                "date": a.date,
                "steps": a.steps,
                "active_kcal": a.active_kcal,
                "avg_hr": a.avg_hr,
                "workout_type": a.workout_type,
                "duration_min": a.duration_min,
                "source": a.source,
            }
            for a in activity
        ]
    )
    if not act_df.empty:
        steps_daily = (
            act_df.dropna(subset=["steps"])
            .groupby("date", as_index=False)["steps"]
            .max()
            .sort_values("date")
        )
        steps_daily["steps_7d_avg"] = steps_daily["steps"].rolling(window=7, min_periods=1).mean().round(0)
    else:
        steps_daily = pd.DataFrame(columns=["date", "steps", "steps_7d_avg"])

    sleep_df = pd.DataFrame(
        [
            {
                "date": s.date,
                "total_hours": round(s.total_minutes / 60.0, 2),
                "deep_hours": round(s.deep_minutes / 60.0, 2) if s.deep_minutes is not None else None,
                "source": s.source,
            }
            for s in sleep
        ]
    )
    if not sleep_df.empty:
        sleep_df = (
            sleep_df.groupby("date", as_index=False)[["total_hours", "deep_hours"]]
            .sum(min_count=1)
            .sort_values("date")
        )
        sleep_df["sleep_7d_avg"] = sleep_df["total_hours"].rolling(window=7, min_periods=1).mean().round(2)

    return {
        "body": body_df,
        "activity": act_df,
        "steps_daily": steps_daily,
        "sleep": sleep_df,
    }
