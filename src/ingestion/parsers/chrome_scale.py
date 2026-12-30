"""Parser for Chrome Technology smart scale exports (CSV / JSON)."""

from __future__ import annotations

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
)
from src.ingestion.schemas import BodyMetricRecord, DataSource, ParsedBundle, ParseErrorItem

TIMESTAMP_ALIASES = (
    "recorded_at",
    "timestamp",
    "time",
    "datetime",
    "date_time",
    "measure_time",
    "data_hora",
    "data",
    "date",
)
WEIGHT_ALIASES = ("weight_kg", "weight", "peso", "peso_kg", "body_weight")
BODY_FAT_ALIASES = (
    "body_fat_pct",
    "body_fat",
    "fat_rate",
    "fat",
    "gordura",
    "gordura_corporal",
    "porcentagem_de_gordura_corporal",
    "bf",
)
MUSCLE_ALIASES = (
    "muscle_mass_kg",
    "muscle_mass",
    "muscle",
    "massa_muscular",
    "massa_muscular_esqueletica",
    "skeletal_muscle",
)
BMI_ALIASES = ("bmi", "imc")


def _positive_or_none(value: float | None) -> float | None:
    if value is None or value <= 0.0:
        return None
    return value


class ChromeScaleParser:
    """Parses body composition files from Chrome Technology scale exports."""

    source_name: DataSource = "chrome_scale"

    def parse(self, content: bytes, file_name: str, tz: ZoneInfo) -> ParsedBundle:
        bundle = ParsedBundle(source=self.source_name)
        rows = self._extract_rows(content, file_name, bundle)

        for idx, raw_row in enumerate(rows, start=1):
            norm = normalize_row(raw_row)
            ts_raw = extract_field(norm, TIMESTAMP_ALIASES)
            weight_raw = extract_field(norm, WEIGHT_ALIASES)

            recorded_at = parse_datetime_flexible(ts_raw, tz)
            if recorded_at is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="recorded_at",
                        reason=f"Timestamp ausente ou inválido: {ts_raw!r}",
                    )
                )
                continue

            weight_kg = parse_float(weight_raw)
            if weight_kg is None:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="weight_kg",
                        reason=f"Peso ausente ou inválido: {weight_raw!r}",
                    )
                )
                continue

            try:
                record = BodyMetricRecord(
                    recorded_at=recorded_at,
                    weight_kg=weight_kg,
                    body_fat_pct=_positive_or_none(parse_float(extract_field(norm, BODY_FAT_ALIASES))),
                    muscle_mass_kg=_positive_or_none(parse_float(extract_field(norm, MUSCLE_ALIASES))),
                    bmi=_positive_or_none(parse_float(extract_field(norm, BMI_ALIASES))),
                    source=self.source_name,
                )
                bundle.body_metrics.append(record)
            except ValidationError as exc:
                bundle.errors.append(
                    ParseErrorItem(
                        row_index=idx,
                        field="body_metrics",
                        reason=str(exc.errors()[0]["msg"]),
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
                for key in ("records", "measurements", "data", "items"):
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
