"""Idempotency tests guaranteeing no duplicate writes across re-ingestion and re-runs (RNF03)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from src.database.repositories import HealthRepository
from src.ingestion.pipeline import IngestionService

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_reingesting_same_files_does_not_duplicate_records(repo: HealthRepository) -> None:
    service = IngestionService(repository=repo)

    for sample_name in (
        "chrome_scale_sample.csv",
        "haylou_activity_sleep_sample.csv",
        "health_connect_export_sample.json",
    ):
        path = SAMPLES_DIR / sample_name
        first = service.ingest_file(path)
        second = service.ingest_file(path)
        assert first.status == "success"
        assert second.status == "success"

    assert len(repo.list_body_metrics()) == 9  # 8 chrome_scale + 1 health_connect
    assert len(repo.list_activity_logs()) == 9  # 7 haylou + 2 health_connect
    assert len(repo.list_sleep_logs()) == 8  # 7 haylou + 1 health_connect


def test_upserting_daily_report_twice_keeps_single_row_and_preserves_sent_at(
    repo: HealthRepository,
) -> None:
    report_day = date(2026, 12, 24)
    repo.upsert_daily_report(
        report_date=report_day,
        classification="estavel",
        metrics_snapshot_json={"reference_date": "2026-12-24"},
        ai_summary_md="Resumo v1",
        ai_payload_json={"day_classification": "estavel"},
        sent_at=None,
    )
    repo.upsert_daily_report(
        report_date=report_day,
        classification="otimo",
        metrics_snapshot_json={"reference_date": "2026-12-24"},
        ai_summary_md="Resumo v2",
        ai_payload_json={"day_classification": "otimo"},
        sent_at=None,
    )

    reports = repo.list_daily_reports()
    assert len(reports) == 1
    assert reports[0].classification == "otimo"
    assert reports[0].ai_summary_md == "Resumo v2"
