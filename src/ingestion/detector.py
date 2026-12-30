"""Automatic biometric source detector (health_connect, haylou, chrome_scale)."""

from __future__ import annotations

from typing import Any

from src.ingestion.parsers.base import decode_csv_rows, decode_json_payload, normalize_header
from src.ingestion.schemas import DataSource


def detect_source(content: bytes, file_name: str) -> DataSource:
    """Detect source from payload structure/headers with filename hints as fallback."""
    lower_name = file_name.lower()

    # 0) Explicit Health Connect / Health Sync / Google Fit filename signature
    if any(
        token in lower_name
        for token in ("health connect", "health_connect", "healthconnect", "health sync", "google fit")
    ):
        return "health_connect"

    # 1) Inspect JSON structure if applicable
    stripped = content.lstrip()
    if lower_name.endswith(".json") or stripped.startswith((b"{", b"[")):
        try:
            payload = decode_json_payload(content)
            keys = _collect_keys(payload)
            if {"record_type", "recordtype", "metric_type"} & keys:
                return "health_connect"
            if {"weight_kg", "weight", "body_fat_pct", "body_fat", "bmi", "peso"} & keys:
                return "chrome_scale"
            if {"steps", "deep_minutes", "sleep_start", "workout_type", "active_kcal"} & keys:
                return "haylou"
        except Exception:
            pass

    # 2) Inspect CSV headers
    try:
        rows = decode_csv_rows(content)
        if rows:
            headers = {normalize_header(k) for k in rows[0] if k}
            if {
                "record_type",
                "recordtype",
                "metric_type",
                "porcentagem_de_gordura_corporal",
                "calorias_ativas",
                "calorias_em_repouso",
                "calorias_totais",
                "duracao_em_segundos",
                "fase_do_sono",
                "tipo_de_atividade",
                "aplicacao_de_origem",
            } & headers:
                return "health_connect"
            if {"weight_kg", "weight", "peso", "body_fat_pct", "body_fat", "gordura", "bmi", "imc"} & headers:
                return "chrome_scale"
            if {
                "steps",
                "passos",
                "active_kcal",
                "avg_hr",
                "workout_type",
                "sleep_start",
                "total_minutes",
                "sleep_minutes",
                "deep_minutes",
            } & headers:
                return "haylou"
    except Exception:
        pass

    # 3) Filename fallback hints
    if "haylou" in lower_name:
        return "haylou"
    if "scale" in lower_name or "balanca" in lower_name or "chrome" in lower_name:
        return "chrome_scale"

    return "unknown"


def _collect_keys(payload: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(payload, dict):
        for k, v in payload.items():
            keys.add(normalize_header(str(k)))
            if isinstance(v, list) and v and isinstance(v[0], dict):
                keys.update(normalize_header(str(sub_k)) for sub_k in v[0])
    elif isinstance(payload, list) and payload and isinstance(payload[0], dict):
        keys.update(normalize_header(str(k)) for k in payload[0])
    return keys
