"""Unit & integration tests for biometric parsers and resilient error logging."""

from __future__ import annotations

from pathlib import Path

from src.database.repositories import HealthRepository
from src.ingestion.detector import detect_source
from src.ingestion.pipeline import IngestionService

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_detect_source_for_all_three_sample_formats() -> None:
    scale_bytes = (SAMPLES_DIR / "chrome_scale_sample.csv").read_bytes()
    haylou_bytes = (SAMPLES_DIR / "haylou_activity_sleep_sample.csv").read_bytes()
    hc_bytes = (SAMPLES_DIR / "health_connect_export_sample.json").read_bytes()

    assert detect_source(scale_bytes, "export1.csv") == "chrome_scale"
    assert detect_source(haylou_bytes, "export2.csv") == "haylou"
    assert detect_source(hc_bytes, "export3.json") == "health_connect"


def test_ingest_chrome_scale_sample(repo: HealthRepository) -> None:
    service = IngestionService(repository=repo)
    summary = service.ingest_file(SAMPLES_DIR / "chrome_scale_sample.csv")

    assert summary.detected_source == "chrome_scale"
    assert summary.status == "success"
    assert summary.rows_processed == 8
    assert summary.rows_skipped == 0
    assert len(repo.list_body_metrics()) == 8


def test_ingest_haylou_activity_and_sleep_sample(repo: HealthRepository) -> None:
    service = IngestionService(repository=repo)
    summary = service.ingest_file(SAMPLES_DIR / "haylou_activity_sleep_sample.csv")

    assert summary.detected_source == "haylou"
    assert summary.status == "success"
    assert summary.rows_skipped == 0
    assert len(repo.list_activity_logs()) == 7
    assert len(repo.list_sleep_logs()) == 7


def test_ingest_health_connect_json_sample(repo: HealthRepository) -> None:
    service = IngestionService(repository=repo)
    summary = service.ingest_file(SAMPLES_DIR / "health_connect_export_sample.json")

    assert summary.detected_source == "health_connect"
    assert summary.status == "success"
    assert summary.rows_skipped == 0
    assert len(repo.list_body_metrics()) == 1
    assert len(repo.list_activity_logs()) == 2  # daily_summary + strength workout
    assert len(repo.list_sleep_logs()) == 1


def test_resilience_to_missing_columns_and_divergent_dates(repo: HealthRepository) -> None:
    """Criterion #2: invalid dates & missing values do not crash pipeline and log structured errors."""
    service = IngestionService(repository=repo)
    summary = service.ingest_file(SAMPLES_DIR / "malformed_missing_cols.csv")

    assert summary.detected_source == "chrome_scale"
    assert summary.status == "partial"
    assert summary.rows_processed == 2  # row 1 (ISO) + row 4 (dd/MM/yyyy + pt-BR decimal comma)
    assert summary.rows_skipped == 2  # row 2 (invalid date) + row 3 (missing weight)
    assert len(summary.errors) == 2

    metrics = repo.list_body_metrics()
    assert len(metrics) == 2
    assert any(abs(m.weight_kg - 79.8) < 1e-6 for m in metrics)

    runs = repo.list_ingestion_runs()
    assert len(runs) == 1
    assert runs[0].status == "partial"
    assert len(runs[0].error_details_json) == 2


def test_unrecognized_file_fails_gracefully_without_crashing(repo: HealthRepository) -> None:
    service = IngestionService(repository=repo)
    summary = service.ingest_bytes(b"foo,bar\n1,2\n", file_name="unknown_data.csv")

    assert summary.detected_source == "unknown"
    assert summary.status == "failed"
    assert summary.rows_processed == 0
    assert summary.rows_skipped == 1
    assert len(repo.list_ingestion_runs()) == 1


def test_settings_defaults_to_sqlite_and_parses_windows_drive_paths() -> None:
    from src.config.settings import Settings

    cfg = Settings(
        _env_file=None,  # type: ignore[call-arg]
        inbox_dir=r'"G:\Meu Drive\HealthOS\inbox"',  # type: ignore[arg-type]
        processed_dir=r"G:\Meu Drive\HealthOS\processed",  # type: ignore[arg-type]
    )
    assert cfg.database_url == "sqlite:///./data/health_os.db"
    assert cfg.inbox_dir == Path(r"G:\Meu Drive\HealthOS\inbox")
    assert cfg.processed_dir == Path(r"G:\Meu Drive\HealthOS\processed")


def test_ingest_inbox_dir_moves_processed_files_with_spaces_and_handles_collisions(
    repo: HealthRepository,
    tmp_path: Path,
) -> None:
    inbox_dir = tmp_path / "Meu Drive" / "HealthOS" / "inbox"
    processed_dir = tmp_path / "Meu Drive" / "HealthOS" / "processed"
    inbox_dir.mkdir(parents=True)

    valid_src = SAMPLES_DIR / "chrome_scale_sample.csv"
    (inbox_dir / "balanca.csv").write_bytes(valid_src.read_bytes())
    (inbox_dir / "invalido.csv").write_bytes(b"foo,bar\n1,2\n")

    service = IngestionService(repository=repo)
    first_run = service.ingest_inbox_dir(inbox_dir=inbox_dir, processed_dir=processed_dir)

    assert len(first_run) == 2
    assert not (inbox_dir / "balanca.csv").exists()
    assert (processed_dir / "balanca.csv").exists()
    # Unrecognized/failed files stay in inbox so they are not silently lost
    assert (inbox_dir / "invalido.csv").exists()

    # Drop a second file with the same name -> must move with unique suffix without failing
    (inbox_dir / "balanca.csv").write_bytes(valid_src.read_bytes())
    second_run = service.ingest_inbox_dir(inbox_dir=inbox_dir, processed_dir=processed_dir)

    assert len(second_run) == 2
    assert not (inbox_dir / "balanca.csv").exists()
    moved_scale_files = list(processed_dir.glob("balanca*.csv"))
    assert len(moved_scale_files) == 2


def test_health_sync_subfolders_dotted_dates_zero_bioimpedance_and_coalesce_merge(
    repo: HealthRepository,
    tmp_path: Path,
) -> None:
    """Validates exact Health Sync export layout (subfolders, YYYY.MM.DD, 0.0 bioimpedance, merged daily activity)."""
    inbox_dir = tmp_path / "Health Sync"
    processed_dir = inbox_dir / "processed"
    (inbox_dir / "Health Sync Peso").mkdir(parents=True)
    (inbox_dir / "Health Sync Passos").mkdir(parents=True)
    (inbox_dir / "Health Sync Energia queimada").mkdir(parents=True)

    (inbox_dir / "Health Sync Peso" / "Peso 2026.12.26 Health Connect.csv").write_text(
        "Data,Hora,Peso,Porcentagem de gordura corporal,Massa muscular\n"
        '2026.12.26 16:18:20,16:18:20,"85.5","0.0","0.0"\n',
        encoding="utf-8",
    )
    # .fit binary file alongside CSV must be silently ignored
    (inbox_dir / "Health Sync Peso" / "Peso 2026.12.26 Health Connect.fit").write_bytes(b"\x0e\x10.FIT")
    (inbox_dir / "Health Sync Passos" / "Passos 2026.12.26 Health Connect.csv").write_text(
        "Data,Hora,Passos\n"
        "2026.12.26 17:58:54,17:58:54,1500\n"
        "2026.12.26 18:30:00,18:30:00,500\n",
        encoding="utf-8",
    )
    (inbox_dir / "Health Sync Energia queimada" / "Energia queimada 2026.12.26 Health Connect.csv").write_text(
        "Data,Hora,Calorias ativas,Calorias em repouso,Calorias totais\n"
        '2026.12.26 00:00:00,00:00:00,"420.5","1309.3","1729.8"\n',
        encoding="utf-8",
    )

    service = IngestionService(repository=repo)
    summaries = service.ingest_inbox_dir(inbox_dir=inbox_dir, processed_dir=processed_dir)

    assert len(summaries) == 3
    assert all(s.status == "success" for s in summaries)
    assert all(s.detected_source == "health_connect" for s in summaries)

    body = repo.list_body_metrics()
    assert len(body) == 1
    assert body[0].weight_kg == 85.5
    assert body[0].body_fat_pct is None  # "0.0" treated as unmeasured
    assert body[0].muscle_mass_kg is None

    # Passos (1500 + 500 = 2000) and Energia queimada (420.5) merged via COALESCE without clobbering
    activities = repo.list_activity_logs()
    assert len(activities) == 1
    assert activities[0].steps == 2000
    assert activities[0].active_kcal == 420.5

    # Subfolder structure preserved in processed_dir, and processed_dir is skipped on next scan
    assert (processed_dir / "Health Sync Peso" / "Peso 2026.12.26 Health Connect.csv").exists()
    assert (processed_dir / "Health Sync Passos" / "Passos 2026.12.26 Health Connect.csv").exists()
    assert service.ingest_inbox_dir(inbox_dir=inbox_dir, processed_dir=processed_dir) == []


def test_health_sync_dormir_and_atividades_dedup_and_workout_parsing(
    repo: HealthRepository,
    tmp_path: Path,
) -> None:
    """Validates Health Sync Dormir (seconds + Google Fit/Health Connect dedup) and Atividades (CYCLING/WALKING)."""
    inbox_dir = tmp_path / "Health Sync"
    (inbox_dir / "Health Sync Dormir").mkdir(parents=True)
    (inbox_dir / "Health Sync Atividades").mkdir(parents=True)

    sleep_csv = (
        "Data,Hora,Duração em segundos,Fase do sono\n"
        "2026.12.29 03:28:00,08:00:00,16320,\n"
    )
    (inbox_dir / "Health Sync Dormir" / "Dormir 2026.12.29 03.28 Google Fit.csv").write_text(
        sleep_csv, encoding="utf-8"
    )
    (inbox_dir / "Health Sync Dormir" / "Dormir 2026.12.29 00.00 Health Connect.csv").write_text(
        sleep_csv, encoding="utf-8"
    )
    (inbox_dir / "Health Sync Atividades" / "CYCLING 2026.12.29 20.46 Google Fit.csv").write_text(
        "Aplicação de origem,Tipo de atividade,Nome da atividade,Data,Hora,Tempo decorrido,Tempo ativo,"
        "Distância (km),Calorias (kcal),Passos,Frequência cardíaca média\n"
        "google_fit,CYCLING,null,2026.12.29 20:46:20,20:46:20,1334,1334,0.0,136.4,0,0\n",
        encoding="utf-8",
    )

    service = IngestionService(repository=repo)
    summaries = service.ingest_inbox_dir(inbox_dir=inbox_dir, processed_dir=None, move_processed=False)

    assert len(summaries) == 3
    assert all(s.status == "success" for s in summaries)

    # Identical sleep session from Google Fit + Health Connect deduplicates to 1 record of 272 min
    sleeps = repo.list_sleep_logs()
    assert len(sleeps) == 1
    assert sleeps[0].total_minutes == 272

    # Cycling workout parsed with exact workout_type and duration in minutes (1334s -> 22 min)
    workouts = [a for a in repo.list_activity_logs() if a.workout_type != "daily_summary"]
    assert len(workouts) == 1
    assert workouts[0].workout_type == "cycling"
    assert workouts[0].duration_min == 22
    assert workouts[0].avg_hr is None



