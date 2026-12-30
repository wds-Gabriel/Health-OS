"""Deterministic synthetic development seed generator (idempotent)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Engine

from src.config.logging import configure_logging, get_logger
from src.config.settings import get_settings
from src.database.engine import create_db_engine, init_db, session_scope
from src.database.repositories import HealthRepository

logger = get_logger(__name__)


def seed_development_data(
    engine: Engine | None = None,
    days: int = 21,
    end_date: date | None = None,
) -> dict[str, int]:
    """Populate realistic synthetic biometric, routine, and schedule records idempotently."""
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    target_end = end_date or datetime.now(tz).date()
    start_day = target_end - timedelta(days=days - 1)

    active_engine = engine or create_db_engine()
    init_db(active_engine)

    body_rows: list[dict[str, object]] = []
    activity_rows: list[dict[str, object]] = []
    sleep_rows: list[dict[str, object]] = []
    calendar_rows: list[dict[str, object]] = []
    notes_to_write: list[tuple[date, int, int, str]] = []

    base_weight = 81.4
    base_bf = 19.6
    workout_schedule = {0: "strength", 2: "running", 4: "strength", 5: "cycling"}

    for offset in range(days):
        current_day = start_day + timedelta(days=offset)
        # Gradual healthy downward trend in weight & body fat
        weight = round(base_weight - offset * 0.06 + ((offset % 3) - 1) * 0.12, 2)
        body_fat = round(base_bf - offset * 0.03 + ((offset % 2) * 0.08), 2)
        muscle = round(36.2 + offset * 0.02, 2)
        bmi = round(weight / (1.78**2), 2)

        recorded_at = datetime.combine(current_day, time(7, 15), tzinfo=tz)
        body_rows.append(
            {
                "recorded_at": recorded_at,
                "weight_kg": weight,
                "body_fat_pct": body_fat,
                "muscle_mass_kg": muscle,
                "bmi": bmi,
                "is_outlier": False,
                "source": "chrome_scale",
            }
        )

        # Inject a deliberate hydration spike (>2.5% in <24h) 3 days before end_date
        if offset == days - 4:
            spike_ts = datetime.combine(current_day, time(19, 30), tzinfo=tz)
            spike_weight = round(weight * 1.034, 2)  # +3.4% outlier
            body_rows.append(
                {
                    "recorded_at": spike_ts,
                    "weight_kg": spike_weight,
                    "body_fat_pct": round(body_fat + 0.5, 2),
                    "muscle_mass_kg": muscle,
                    "bmi": round(spike_weight / (1.78**2), 2),
                    "is_outlier": False,  # ETL will detect and flag this automatically
                    "source": "chrome_scale",
                }
            )

        weekday = current_day.weekday()
        steps = 7600 + (offset % 5) * 950 + (1800 if weekday in workout_schedule else 0)
        activity_rows.append(
            {
                "date": current_day,
                "steps": steps,
                "active_kcal": float(round(380 + steps * 0.035, 1)),
                "avg_hr": float(66 + (offset % 6)),
                "workout_type": "daily_summary",
                "duration_min": None,
                "source": "haylou",
            }
        )

        if weekday in workout_schedule:
            w_type = workout_schedule[weekday]
            activity_rows.append(
                {
                    "date": current_day,
                    "steps": None,
                    "active_kcal": 420.0 if w_type == "running" else 340.0,
                    "avg_hr": 144.0 if w_type == "running" else 126.0,
                    "workout_type": w_type,
                    "duration_min": 50 if w_type == "strength" else 40,
                    "source": "haylou",
                }
            )

        sleep_minutes = 415 + ((offset * 17) % 65) - (45 if weekday == 3 else 0)
        deep_minutes = int(sleep_minutes * 0.23)
        sleep_start = datetime.combine(current_day - timedelta(days=1), time(23, 15), tzinfo=tz)
        sleep_end = sleep_start + timedelta(minutes=sleep_minutes)
        sleep_rows.append(
            {
                "date": current_day,
                "sleep_start": sleep_start,
                "sleep_end": sleep_end,
                "total_minutes": sleep_minutes,
                "deep_minutes": deep_minutes,
                "source": "haylou",
            }
        )

        # Schedule & tasks (lighter on weekends)
        if weekday < 5:
            meetings = 3 + (offset % 4)
            busy_min = meetings * 50
            free_slots = [
                {"start": "07:00", "end": "08:30", "duration_minutes": 90},
                {"start": "12:00", "end": "13:15", "duration_minutes": 75},
                {"start": "18:30", "end": "20:30", "duration_minutes": 120},
            ]
            completed = 4 + (offset % 3)
            pending = 1 + (offset % 3)
        else:
            meetings = 0
            busy_min = 0
            free_slots = [
                {"start": "08:00", "end": "12:00", "duration_minutes": 240},
                {"start": "15:00", "end": "19:00", "duration_minutes": 240},
            ]
            completed = 3
            pending = 1

        calendar_rows.append(
            {
                "date": current_day,
                "meetings_count": meetings,
                "busy_minutes": busy_min,
                "free_slots_json": free_slots,
                "tasks_completed": completed,
                "tasks_pending": pending,
            }
        )

        if offset >= days - 7:
            energy = 4 if sleep_minutes >= 420 else 3
            soreness = 3 if weekday in workout_schedule else 2
            note_text = (
                "Boa disposição matinal, hidratação em dia."
                if energy >= 4
                else "Noite um pouco curta, foco em recuperação e treino moderado."
            )
            notes_to_write.append((current_day, energy, soreness, note_text))

    with session_scope(active_engine) as session:
        repo = HealthRepository(session)
        counts = {
            "body_metrics": repo.upsert_body_metrics(body_rows),
            "activity_logs": repo.upsert_activity_logs(activity_rows),
            "sleep_logs": repo.upsert_sleep_logs(sleep_rows),
            "calendar_tasks_daily": repo.upsert_calendar_tasks_daily(calendar_rows),
            "daily_notes": len(notes_to_write),
        }
        for n_date, energy, soreness, text in notes_to_write:
            repo.upsert_daily_note(n_date, energy, soreness, text)

    logger.info("Development seed completed", extra={"context": counts})
    return counts


def main() -> None:
    configure_logging()
    counts = seed_development_data()
    print("Seed concluído com sucesso:", counts)


if __name__ == "__main__":
    main()
