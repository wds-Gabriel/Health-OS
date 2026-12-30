"""Parser for Haylou smartwatch exports (activity, workouts, and sleep)."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from src.ingestion.parsers.base import (
    decode_csv_rows,
    decode_json_payload,
    extract_field,
    normalize_row,
    parse_date_flexible,
    parse_datetime_flexible,
    parse_float,
    parse_int,
)
from src.ingestion.schemas import (
    ActivityLogRecord,
    DataSource,
    ParsedBundle,
    ParseErrorItem,
    SleepLogRecord,
)

DATE_ALIASES = ("date", "data", "day", "recorded_at", "timestamp", "start_time")
STEPS_ALIASES = ("steps", "passos", "step_count", "total_steps")
KCAL_ALIASES = ("active_kcal", "calories", "kcal", "calorias", "active_calories")
HR_ALIASES = ("avg_hr", "heart_rate", "avg_heart_rate", "fc_media", "bpm")
WORKOUT_ALIASES = ("workout_type", "workout", "sport", "exercise_type", "atividade", "treino")
DURATION_ALIASES = ("duration_min", "duration", "workout_duration", "duracao_min", "duracao")

SLEEP_START_ALIASES = ("sleep_start", "bedtime", "inicio_sono")
SLEEP_END_ALIASES = ("sleep_end", "wake_time", "fim_sono")
SLEEP_TOTAL_ALIASES = ("total_minutes", "sleep_minutes", "total_sleep_min", "sono_total_min", "sleep_hours")
SLEEP_DEEP_ALIASES = ("deep_minutes", "deep_sleep_min", "sono_profundo_min", "deep_sleep")


class HaylouParser:
    """Parses activity and sleep exports from Haylou smartwatch companion apps."""

    source_name: DataSource = "haylou"

    def parse(self, content: bytes, file_name: str, tz: ZoneInfo) -> ParsedBundle:
        bundle = ParsedBundle(source=self.source_name)
        rows = self._extract_rows(content, file_name, bundle)

        for idx, raw_row in enumerate(rows, start=1):
            norm = normalize_row(raw_row)
            row_date = parse_date_flexible(extract_field(norm, DATE_ALIASES), tz)

            if row_date is None:
                sleep_end_dt = parse_datetime_flexible(extract_field(norm, SLEEP_END_ALIASES), tz)
                if sleep_end_dt is not None:
                    row_date = sleep_end_dt.astimezone(tz).date()

            if row_date is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="date",
                        reason="Data ausente ou em formato não reconhecido.",
                    )
                )
                continue

            parsed_any = False

            # 1) Activity / workout metrics
            steps = parse_int(extract_field(norm, STEPS_ALIASES))
            active_kcal = parse_float(extract_field(norm, KCAL_ALIASES))
            avg_hr = parse_float(extract_field(norm, HR_ALIASES))
            workout_raw = extract_field(norm, WORKOUT_ALIASES)
            workout_type = str(workout_raw).strip().lower() if workout_raw is not None else "daily_summary"
            if not workout_type or workout_type in {"none", "null", "na", "-"}:
                workout_type = "daily_summary"
            duration_min = parse_int(extract_field(norm, DURATION_ALIASES))

            if any(v is not None for v in (steps, active_kcal, avg_hr, duration_min)) or (
                workout_type != "daily_summary"
            ):
                try:
                    bundle.activity_logs.append(
                        ActivityLogRecord(
                            date=row_date,
                            steps=steps,
                            active_kcal=active_kcal,
                            avg_hr=avg_hr,
                            workout_type=workout_type,
                            duration_min=duration_min,
                            source=self.source_name,
                        )
                    )
                    parsed_any = True
                except ValidationError as exc:
                    bundle.errors.append(
                        ParseErrorItem(
                            row_index=idx,
                            field="activity_logs",
                            reason=str(exc.errors()[0]["msg"]),
                        )
                    )

            # 2) Sleep metrics (optional on the same row or dedicated rows)
            sleep_start = parse_datetime_flexible(extract_field(norm, SLEEP_START_ALIASES), tz)
            sleep_end = parse_datetime_flexible(extract_field(norm, SLEEP_END_ALIASES), tz)
            total_min_raw = extract_field(norm, SLEEP_TOTAL_ALIASES)
            deep_min = parse_int(extract_field(norm, SLEEP_DEEP_ALIASES))

            total_min: int | None = None
            if total_min_raw is not None:
                val = parse_float(total_min_raw)
                if val is not None:
                    # Convert hours to minutes if column is explicitly sleep_hours or <= 24.0
                    if "sleep_hours" in norm and norm["sleep_hours"] == total_min_raw:
                        total_min = int(round(val * 60))
                    else:
                        total_min = int(round(val))

            if sleep_start is not None and sleep_end is not None:
                if total_min is None:
                    total_min = int((sleep_end - sleep_start).total_seconds() // 60)
            elif total_min is not None and total_min > 0:
                # Synthesize deterministic session timestamps anchored at 07:00 on row_date
                sleep_end = datetime.combine(row_date, time(7, 0), tzinfo=tz)
                sleep_start = sleep_end - timedelta(minutes=total_min)

            if sleep_start is not None and sleep_end is not None and total_min is not None:
                try:
                    bundle.sleep_logs.append(
                        SleepLogRecord(
                            date=row_date,
                            sleep_start=sleep_start,
                            sleep_end=sleep_end,
                            total_minutes=total_min,
                            deep_minutes=deep_min,
                            source=self.source_name,
                        )
                    )
                    parsed_any = True
                except ValidationError as exc:
                    bundle.errors.append(
                        ParseErrorItem(
                            row_index=idx,
                            field="sleep_logs",
                            reason=str(exc.errors()[0]["msg"]),
                        )
                    )

            if not parsed_any:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="row",
                        reason="Nenhuma métrica de atividade ou sono reconhecida na linha.",
                    )
                )

        return bundle

    def _extract_rows(
        self,
        content: bytes,
        file_name: str,
        bundle: ParsedBundle,
    ) -> list[dict[str, Any]]:
        if file_name.lower().endswith(".json") or content.lstrip().startswith((b"{", b"[")):
            try:
                payload = decode_json_payload(content)
            except Exception as exc:
                bundle.errors.append(ParseErrorItem(reason=f"JSON inválido: {exc}"))
                return []
            if isinstance(payload, list):
                return [item for item in payload if isinstance(item, dict)]
            if isinstance(payload, dict):
                for key in ("records", "activities", "data", "items"):
                    val = payload.get(key)
                    if isinstance(val, list):
                        return [item for item in val if isinstance(item, dict)]
                return [payload]
            return []

        try:
            return decode_csv_rows(content)
        except Exception as exc:
            bundle.errors.append(ParseErrorItem(reason=f"CSV inválido: {exc}"))
            return []
