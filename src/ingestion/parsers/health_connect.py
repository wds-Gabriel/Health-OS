"""Parser for Android Health Connect & Health Sync exports (JSON / CSV)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from src.ingestion.parsers.base import (
    decode_csv_rows,
    decode_json_payload,
    extract_field,
    normalize_row,
    parse_datetime_flexible,
    parse_float,
    parse_int,
)
from src.ingestion.schemas import (
    ActivityLogRecord,
    BodyMetricRecord,
    DataSource,
    ParsedBundle,
    ParseErrorItem,
    SleepLogRecord,
)

RECORD_TYPE_ALIASES = ("record_type", "recordtype", "metric_type", "type")
START_ALIASES = ("start_time", "starttime", "recorded_at", "timestamp", "time", "data_hora", "data", "date")
END_ALIASES = ("end_time", "endtime", "sleep_end", "fim")

WEIGHT_ALIASES = ("weight_kg", "weight", "peso", "peso_kg")
BODY_FAT_ALIASES = ("body_fat_pct", "body_fat", "porcentagem_de_gordura_corporal", "gordura_corporal")
MUSCLE_ALIASES = ("muscle_mass_kg", "muscle_mass", "massa_muscular", "massa_muscular_esqueletica")
BMI_ALIASES = ("bmi", "imc")
STEPS_ALIASES = ("count", "steps", "passos")
ACTIVE_KCAL_ALIASES = ("active_kcal", "calorias_ativas", "active_calories", "calories", "calorias", "energy_kcal")
TOTAL_KCAL_ALIASES = ("calorias_totais", "total_calories")
HR_ALIASES = (
    "avg_hr",
    "heart_rate",
    "bpm",
    "frequencia_cardiaca",
    "frequencia_cardiaca_media",
    "batimentos_cardiacos",
)
WORKOUT_TYPE_ALIASES = ("tipo_de_atividade", "exercise_type", "workout_type", "activity_type")
DURATION_SEC_ALIASES = ("tempo_ativo", "tempo_decorrido", "duracao_em_segundos", "duration_seconds")


def _positive_or_none(value: float | None) -> float | None:
    if value is None or value <= 0.0:
        return None
    return value


class HealthConnectParser:
    """Parses Health Connect JSON/CSV exports and Health Sync per-category CSV exports."""

    source_name: DataSource = "health_connect"

    def parse(self, content: bytes, file_name: str, tz: ZoneInfo) -> ParsedBundle:
        bundle = ParsedBundle(source=self.source_name)
        rows = self._extract_rows(content, file_name, bundle)
        if not rows:
            return bundle

        first_norm = normalize_row(rows[0])
        if extract_field(first_norm, RECORD_TYPE_ALIASES) is not None:
            self._parse_typed_records(rows, tz, bundle)
        else:
            self._parse_health_sync_flat_csv(rows, tz, bundle)

        return bundle

    def _parse_health_sync_flat_csv(
        self,
        rows: list[dict[str, Any]],
        tz: ZoneInfo,
        bundle: ParsedBundle,
    ) -> None:
        """Parse flat Health Sync CSV exports (Peso, Passos, Energia queimada, Atividades, Dormir, FC)."""
        steps_by_date: dict[date, int] = {}
        kcal_by_date: dict[date, float] = {}
        hr_samples_by_date: dict[date, list[float]] = {}
        sleep_stage_rows: list[tuple[datetime, int, str]] = []

        for idx, raw_row in enumerate(rows, start=1):
            norm = normalize_row(raw_row)
            start_dt = parse_datetime_flexible(extract_field(norm, START_ALIASES), tz)
            if start_dt is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="data",
                        reason="Data/hora ausente ou inválida no arquivo Health Sync.",
                    )
                )
                continue

            row_date = start_dt.astimezone(tz).date()
            parsed_any = False

            # 0) Dedicated Workout / Activity Session CSV (Health Sync Atividades)
            if any(alias in norm for alias in WORKOUT_TYPE_ALIASES):
                raw_type = extract_field(norm, WORKOUT_TYPE_ALIASES)
                workout_type = str(raw_type or "workout").strip().lower()
                if not workout_type or workout_type in {"null", "none", "-"}:
                    workout_type = "workout"

                dur_sec = parse_float(extract_field(norm, ("tempo_ativo", "tempo_decorrido")))
                duration_min = max(1, int(round(dur_sec / 60.0))) if dur_sec and dur_sec > 0 else None
                kcal = parse_float(extract_field(norm, ACTIVE_KCAL_ALIASES))
                raw_hr = parse_float(extract_field(norm, HR_ALIASES))
                avg_hr = raw_hr if raw_hr is not None and 30.0 <= raw_hr <= 240.0 else None
                raw_steps = parse_int(extract_field(norm, STEPS_ALIASES))
                workout_steps = raw_steps if raw_steps is not None and raw_steps > 0 else None

                try:
                    bundle.activity_logs.append(
                        ActivityLogRecord(
                            date=row_date,
                            steps=workout_steps,
                            active_kcal=round(kcal, 2) if kcal is not None and kcal >= 0 else None,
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
                continue

            # 1) Dedicated Sleep CSV (Health Sync Dormir: `Duração em segundos`, `Fase do sono`)
            if "duracao_em_segundos" in norm or "fase_do_sono" in norm:
                dur_sec = parse_float(extract_field(norm, ("duracao_em_segundos", "duration_seconds")))
                stage_raw = extract_field(norm, ("fase_do_sono", "sleep_stage"))
                stage = str(stage_raw).strip().lower() if stage_raw is not None else ""
                if dur_sec is None or dur_sec <= 0:
                    bundle.errors.append(
                        ParseErrorItem(
                            row_index=idx,
                            field="duracao_em_segundos",
                            reason="Duração de sono ausente ou inválida.",
                        )
                    )
                    continue
                if stage:
                    sleep_stage_rows.append((start_dt, int(round(dur_sec)), stage))
                    parsed_any = True
                else:
                    total_min = max(1, int(round(dur_sec / 60.0)))
                    end_dt = start_dt + timedelta(seconds=int(round(dur_sec)))
                    try:
                        bundle.sleep_logs.append(
                            SleepLogRecord(
                                date=end_dt.astimezone(tz).date(),
                                sleep_start=start_dt,
                                sleep_end=end_dt,
                                total_minutes=total_min,
                                deep_minutes=None,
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
                continue

            # 2) Weight / Body Composition (Health Sync Peso)
            if any(alias in norm for alias in WEIGHT_ALIASES):
                weight = parse_float(extract_field(norm, WEIGHT_ALIASES))
                if weight is None or weight <= 0.0:
                    bundle.errors.append(
                        ParseErrorItem(row_index=idx, field="peso", reason="Peso ausente ou inválido.")
                    )
                else:
                    try:
                        bundle.body_metrics.append(
                            BodyMetricRecord(
                                recorded_at=start_dt,
                                weight_kg=weight,
                                body_fat_pct=_positive_or_none(
                                    parse_float(extract_field(norm, BODY_FAT_ALIASES))
                                ),
                                muscle_mass_kg=_positive_or_none(
                                    parse_float(extract_field(norm, MUSCLE_ALIASES))
                                ),
                                bmi=_positive_or_none(parse_float(extract_field(norm, BMI_ALIASES))),
                                source=self.source_name,
                            )
                        )
                        parsed_any = True
                    except ValidationError as exc:
                        bundle.errors.append(
                            ParseErrorItem(
                                row_index=idx,
                                field="body_metrics",
                                reason=str(exc.errors()[0]["msg"]),
                            )
                        )

            # 3) Steps (Health Sync Passos) — sum interval samples per day
            if any(alias in norm for alias in STEPS_ALIASES):
                steps = parse_int(extract_field(norm, STEPS_ALIASES))
                if steps is not None and steps >= 0:
                    steps_by_date[row_date] = steps_by_date.get(row_date, 0) + steps
                    parsed_any = True

            # 4) Energy / Calories (Health Sync Energia queimada)
            if any(alias in norm for alias in ACTIVE_KCAL_ALIASES) or any(
                alias in norm for alias in TOTAL_KCAL_ALIASES
            ):
                active_kcal = parse_float(extract_field(norm, ACTIVE_KCAL_ALIASES))
                if active_kcal is not None and active_kcal >= 0.0:
                    kcal_by_date[row_date] = round(kcal_by_date.get(row_date, 0.0) + active_kcal, 2)
                    parsed_any = True

            # 5) Heart Rate
            if any(alias in norm for alias in HR_ALIASES):
                hr = parse_float(extract_field(norm, HR_ALIASES))
                if hr is not None and 30.0 <= hr <= 240.0:
                    hr_samples_by_date.setdefault(row_date, []).append(hr)
                    parsed_any = True

            # 6) Generic Sleep fallback (Duracao / Inicio / Fim)
            if any(k in norm for k in ("duracao", "sono_total", "total_minutes", "sleep_end", "fim")):
                sleep_end_dt = parse_datetime_flexible(extract_field(norm, END_ALIASES), tz)
                dur_min = parse_int(
                    extract_field(norm, ("total_minutes", "duracao_min", "duracao", "sono_total"))
                )
                deep_min = parse_int(
                    extract_field(norm, ("deep_minutes", "sono_profundo", "sono_profundo_min"))
                )
                if sleep_end_dt is not None and dur_min is None and sleep_end_dt > start_dt:
                    dur_min = int((sleep_end_dt - start_dt).total_seconds() // 60)
                elif sleep_end_dt is None and dur_min is not None and dur_min > 0:
                    sleep_end_dt = start_dt + timedelta(minutes=dur_min)
                if sleep_end_dt is not None and dur_min is not None and dur_min > 0:
                    try:
                        bundle.sleep_logs.append(
                            SleepLogRecord(
                                date=sleep_end_dt.astimezone(tz).date(),
                                sleep_start=start_dt,
                                sleep_end=sleep_end_dt,
                                total_minutes=dur_min,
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
                        reason="Nenhuma métrica suportada encontrada na linha Health Sync.",
                    )
                )

        # Consolidate staged sleep rows if present
        if sleep_stage_rows:
            sleep_stage_rows.sort(key=lambda item: item[0])
            session_start = sleep_stage_rows[0][0]
            session_end = max(ts + timedelta(seconds=sec) for ts, sec, _ in sleep_stage_rows)
            total_sec = sum(
                sec for _, sec, stage in sleep_stage_rows
                if not any(awake in stage for awake in ("awake", "acordado"))
            )
            deep_sec = sum(
                sec for _, sec, stage in sleep_stage_rows
                if any(deep in stage for deep in ("deep", "profundo"))
            )
            total_min = max(1, int(round(total_sec / 60.0)))
            deep_min = int(round(deep_sec / 60.0)) if deep_sec > 0 else None
            try:
                bundle.sleep_logs.append(
                    SleepLogRecord(
                        date=session_end.astimezone(tz).date(),
                        sleep_start=session_start,
                        sleep_end=session_end,
                        total_minutes=total_min,
                        deep_minutes=deep_min,
                        source=self.source_name,
                    )
                )
            except ValidationError as exc:
                bundle.errors.append(
                    ParseErrorItem(field="sleep_logs", reason=str(exc.errors()[0]["msg"]))
                )

        # Emit consolidated daily activity records for steps / calories / avg_hr
        all_act_dates = sorted(set(steps_by_date) | set(kcal_by_date) | set(hr_samples_by_date))
        for act_day in all_act_dates:
            hr_list = hr_samples_by_date.get(act_day)
            avg_hr = round(sum(hr_list) / len(hr_list), 1) if hr_list else None
            try:
                bundle.activity_logs.append(
                    ActivityLogRecord(
                        date=act_day,
                        steps=steps_by_date.get(act_day),
                        active_kcal=kcal_by_date.get(act_day),
                        avg_hr=avg_hr,
                        workout_type="daily_summary",
                        source=self.source_name,
                    )
                )
            except ValidationError as exc:
                bundle.errors.append(
                    ParseErrorItem(field="activity_logs", reason=str(exc.errors()[0]["msg"]))
                )

    def _parse_typed_records(
        self,
        rows: list[dict[str, Any]],
        tz: ZoneInfo,
        bundle: ParsedBundle,
    ) -> None:
        """Parse Health Connect JSON/CSV records carrying explicit `recordType` / `metric_type`."""
        body_by_ts: dict[datetime, dict[str, Any]] = {}

        for idx, raw_row in enumerate(rows, start=1):
            norm = normalize_row(raw_row)
            rec_type_raw = extract_field(norm, RECORD_TYPE_ALIASES)
            if rec_type_raw is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="record_type",
                        reason="Coluna/chave 'recordType' ou 'metric_type' ausente.",
                    )
                )
                continue

            rec_type = str(rec_type_raw).strip().lower()
            start_dt = parse_datetime_flexible(extract_field(norm, START_ALIASES), tz)
            end_dt = parse_datetime_flexible(extract_field(norm, END_ALIASES), tz)

            if start_dt is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="recorded_at",
                        reason="Timestamp ausente ou inválido no registro Health Connect.",
                    )
                )
                continue

            if rec_type in {"weight", "weightrecord", "body_weight", "body_metrics"}:
                weight = parse_float(extract_field(norm, ("weight_kg", "weight", "value")))
                if weight is None:
                    bundle.errors.append(
                        ParseErrorItem(row_index=idx, field="weight_kg", reason="Peso inválido.")
                    )
                    continue
                entry = body_by_ts.setdefault(start_dt, {"recorded_at": start_dt})
                entry["weight_kg"] = weight
                if (bf := _positive_or_none(parse_float(extract_field(norm, BODY_FAT_ALIASES)))) is not None:
                    entry["body_fat_pct"] = bf
                if (mm := _positive_or_none(parse_float(extract_field(norm, MUSCLE_ALIASES)))) is not None:
                    entry["muscle_mass_kg"] = mm
                if (bmi := _positive_or_none(parse_float(extract_field(norm, BMI_ALIASES)))) is not None:
                    entry["bmi"] = bmi

            elif rec_type in {"bodyfat", "bodyfatrecord", "body_fat"}:
                bf = _positive_or_none(parse_float(extract_field(norm, ("percentage", "body_fat_pct", "value"))))
                if bf is not None:
                    entry = body_by_ts.setdefault(start_dt, {"recorded_at": start_dt})
                    entry["body_fat_pct"] = bf

            elif rec_type in {"steps", "stepsrecord", "activity", "daily_summary"}:
                steps = parse_int(extract_field(norm, ("count", "steps", "value")))
                kcal = parse_float(extract_field(norm, ACTIVE_KCAL_ALIASES))
                hr = parse_float(extract_field(norm, HR_ALIASES))
                try:
                    bundle.activity_logs.append(
                        ActivityLogRecord(
                            date=start_dt.astimezone(tz).date(),
                            steps=steps,
                            active_kcal=kcal,
                            avg_hr=hr,
                            workout_type="daily_summary",
                            source=self.source_name,
                        )
                    )
                except ValidationError as exc:
                    bundle.errors.append(
                        ParseErrorItem(
                            row_index=idx,
                            field="activity_logs",
                            reason=str(exc.errors()[0]["msg"]),
                        )
                    )

            elif rec_type in {"exercisesession", "exercisesessionrecord", "workout"}:
                workout_name = str(
                    extract_field(norm, ("exercise_type", "workout_type", "title")) or "workout"
                ).strip().lower()
                duration = parse_int(extract_field(norm, ("duration_min", "duration")))
                if duration is None and end_dt is not None and end_dt > start_dt:
                    duration = int((end_dt - start_dt).total_seconds() // 60)
                kcal = parse_float(extract_field(norm, ACTIVE_KCAL_ALIASES))
                hr = parse_float(extract_field(norm, HR_ALIASES))
                try:
                    bundle.activity_logs.append(
                        ActivityLogRecord(
                            date=start_dt.astimezone(tz).date(),
                            active_kcal=kcal,
                            avg_hr=hr,
                            workout_type=workout_name,
                            duration_min=duration,
                            source=self.source_name,
                        )
                    )
                except ValidationError as exc:
                    bundle.errors.append(
                        ParseErrorItem(row_index=idx, field="workout", reason=str(exc.errors()[0]["msg"]))
                    )

            elif rec_type in {"sleepsession", "sleepsessionrecord", "sleep"}:
                if end_dt is None:
                    bundle.errors.append(
                        ParseErrorItem(row_index=idx, field="end_time", reason="sleep_end ausente.")
                    )
                    continue
                total_min = parse_int(extract_field(norm, ("total_minutes", "duration_min")))
                if total_min is None:
                    total_min = int((end_dt - start_dt).total_seconds() // 60)
                deep_min = parse_int(extract_field(norm, ("deep_minutes", "deep_sleep_min")))
                try:
                    bundle.sleep_logs.append(
                        SleepLogRecord(
                            date=end_dt.astimezone(tz).date(),
                            sleep_start=start_dt,
                            sleep_end=end_dt,
                            total_minutes=total_min,
                            deep_minutes=deep_min,
                            source=self.source_name,
                        )
                    )
                except ValidationError as exc:
                    bundle.errors.append(
                        ParseErrorItem(
                            row_index=idx,
                            field="sleep_logs",
                            reason=str(exc.errors()[0]["msg"]),
                        )
                    )
            else:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="record_type",
                        reason=f"Tipo de registro não suportado: {rec_type_raw!r}",
                    )
                )

        for ts, payload in sorted(body_by_ts.items()):
            if "weight_kg" not in payload:
                bundle.errors.append(
                    ParseErrorItem(
                        field="weight_kg",
                        reason=f"Registro corporal em {ts.isoformat()} sem peso associado.",
                    )
                )
                continue
            try:
                bundle.body_metrics.append(
                    BodyMetricRecord(
                        recorded_at=ts,
                        weight_kg=payload["weight_kg"],
                        body_fat_pct=payload.get("body_fat_pct"),
                        muscle_mass_kg=payload.get("muscle_mass_kg"),
                        bmi=payload.get("bmi"),
                        source=self.source_name,
                    )
                )
            except ValidationError as exc:
                bundle.errors.append(
                    ParseErrorItem(field="body_metrics", reason=str(exc.errors()[0]["msg"]))
                )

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
                for key in ("records", "data", "entries", "items"):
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


# Keep `time` imported if needed for future extensions
_ = time
