"""Deterministic outlier detection for smart scale measurements (RF03)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from src.database.repositories import HealthRepository


class _WeightPoint(Protocol):
    id: int
    recorded_at: datetime
    weight_kg: float
    is_outlier: bool


def detect_scale_outliers(
    metrics: list[_WeightPoint],
    threshold_pct: float = 2.5,
    window_hours: float = 24.0,
) -> list[int]:
    """Flag scale readings varying > `threshold_pct` within `window_hours` of last valid reading.

    Returns the list of IDs flagged as outliers.
    """
    if not metrics:
        return []

    ordered = sorted(metrics, key=lambda item: item.recorded_at)
    max_delta = timedelta(hours=window_hours)

    outlier_ids: list[int] = []
    last_valid_ts: datetime | None = None
    last_valid_weight: float | None = None

    for point in ordered:
        if last_valid_ts is None or last_valid_weight is None or last_valid_weight <= 0:
            point.is_outlier = False
            last_valid_ts = point.recorded_at
            last_valid_weight = point.weight_kg
            continue

        elapsed = point.recorded_at - last_valid_ts
        pct_change = abs(point.weight_kg - last_valid_weight) / last_valid_weight * 100.0

        if elapsed <= max_delta and pct_change > threshold_pct:
            point.is_outlier = True
            outlier_ids.append(point.id)
        else:
            point.is_outlier = False
            last_valid_ts = point.recorded_at
            last_valid_weight = point.weight_kg

    return outlier_ids


def flag_scale_outliers_in_db(
    repository: HealthRepository,
    threshold_pct: float = 2.5,
    window_hours: float = 24.0,
) -> int:
    """Re-evaluate scale outlier flags in the database deterministically."""
    metrics = repository.list_body_metrics()
    outlier_ids = detect_scale_outliers(
        metrics=metrics,  # type: ignore[arg-type]
        threshold_pct=threshold_pct,
        window_hours=window_hours,
    )
    return len(outlier_ids)
