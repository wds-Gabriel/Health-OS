"""End-to-end file ingestion service with idempotent persistence and structured logging."""

from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from src.config.logging import get_logger
from src.database.repositories import HealthRepository
from src.ingestion.detector import detect_source
from src.ingestion.parsers import (
    BaseParser,
    ChromeScaleParser,
    HaylouParser,
    HealthConnectParser,
)
from src.ingestion.schemas import DataSource, IngestionSummary, ParseErrorItem

logger = get_logger(__name__)

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".csv", ".json"})


class IngestionService:
    """Coordinates source detection, resilient parsing, and idempotent DB upserts."""

    def __init__(
        self,
        repository: HealthRepository,
        timezone: str = "America/Sao_Paulo",
    ) -> None:
        self._repo = repository
        self._tz = ZoneInfo(timezone)
        self._parsers: dict[DataSource, BaseParser] = {
            "chrome_scale": ChromeScaleParser(),
            "haylou": HaylouParser(),
            "health_connect": HealthConnectParser(),
        }

    def ingest_bytes(
        self,
        content: bytes,
        file_name: str,
        source_override: DataSource | None = None,
    ) -> IngestionSummary:
        """Parse and idempotently persist raw CSV/JSON bytes without crashing on bad rows."""
        file_hash = hashlib.sha256(content).hexdigest()
        source = source_override if source_override and source_override != "unknown" else detect_source(content, file_name)

        if source not in self._parsers:
            err = ParseErrorItem(
                field="source",
                reason=f"Fonte não identificada automaticamente para o arquivo '{file_name}'.",
            )
            logger.warning(
                "File ingestion failed: unrecognized source",
                extra={"context": {"file_name": file_name, "file_hash": file_hash[:12]}},
            )
            self._repo.record_ingestion_run(
                file_name=file_name,
                file_hash=file_hash,
                detected_source="unknown",
                status="failed",
                rows_processed=0,
                rows_skipped=1,
                error_details=[err.model_dump()],
            )
            return IngestionSummary(
                file_name=file_name,
                file_hash=file_hash,
                detected_source="unknown",
                status="failed",
                rows_processed=0,
                rows_skipped=1,
                errors=[err],
            )

        parser = self._parsers[source]
        bundle = parser.parse(content, file_name, self._tz)

        processed = 0
        if bundle.body_metrics:
            processed += self._repo.upsert_body_metrics(
                [r.model_dump() for r in bundle.body_metrics]
            )
        if bundle.activity_logs:
            processed += self._repo.upsert_activity_logs(
                [r.model_dump() for r in bundle.activity_logs]
            )
        if bundle.sleep_logs:
            processed += self._repo.upsert_sleep_logs(
                [r.model_dump() for r in bundle.sleep_logs]
            )

        skipped = len(bundle.errors)
        status: Literal["success", "partial", "failed"]
        if processed > 0 and skipped == 0:
            status = "success"
        elif processed > 0 and skipped > 0:
            status = "partial"
        else:
            status = "failed"

        self._repo.record_ingestion_run(
            file_name=file_name,
            file_hash=file_hash,
            detected_source=source,
            status=status,
            rows_processed=processed,
            rows_skipped=skipped,
            error_details=[e.model_dump() for e in bundle.errors],
        )

        log_context = {
            "file_name": file_name,
            "source": source,
            "status": status,
            "rows_processed": processed,
            "rows_skipped": skipped,
        }
        if skipped > 0:
            logger.warning("Ingestion completed with skipped rows", extra={"context": log_context})
        else:
            logger.info("Ingestion completed successfully", extra={"context": log_context})

        return IngestionSummary(
            file_name=file_name,
            file_hash=file_hash,
            detected_source=source,
            status=status,
            rows_processed=processed,
            rows_skipped=skipped,
            errors=bundle.errors,
        )

    def ingest_file(
        self,
        file_path: Path,
        source_override: DataSource | None = None,
    ) -> IngestionSummary:
        """Read and ingest a single file from disk."""
        return self.ingest_bytes(
            content=file_path.read_bytes(),
            file_name=file_path.name,
            source_override=source_override,
        )

    def ingest_inbox_dir(
        self,
        inbox_dir: Path,
        processed_dir: Path | None = None,
        move_processed: bool = True,
    ) -> list[IngestionSummary]:
        """Recursively scan `inbox_dir` for CSV/JSON files and optionally move processed files."""
        if not inbox_dir.exists():
            logger.warning(
                "Configured INBOX_DIR does not exist",
                extra={"context": {"inbox_dir": str(inbox_dir)}},
            )
            return []

        summaries: list[IngestionSummary] = []
        candidates = list_inbox_files(inbox_dir, processed_dir)
        for path in candidates:
            summary = self.ingest_file(path)
            summaries.append(summary)
            if move_processed and processed_dir is not None and summary.status in {"success", "partial"}:
                try:
                    rel_parent = path.parent.relative_to(inbox_dir)
                    target_dir = processed_dir / rel_parent if str(rel_parent) != "." else processed_dir
                    target_dir.mkdir(parents=True, exist_ok=True)
                    destination = _resolve_unique_destination(target_dir, path.name)
                    shutil.move(str(path), str(destination))
                    logger.info(
                        "Moved processed file to PROCESSED_DIR",
                        extra={
                            "context": {
                                "file_name": path.name,
                                "destination": str(destination),
                            }
                        },
                    )
                except OSError as exc:
                    logger.error(
                        "Failed to move processed file to PROCESSED_DIR",
                        extra={
                            "context": {
                                "file_name": path.name,
                                "processed_dir": str(processed_dir),
                                "error": str(exc),
                            }
                        },
                    )

        return summaries


def list_inbox_files(inbox_dir: Path, processed_dir: Path | None = None) -> list[Path]:
    """Return sorted CSV/JSON files inside `inbox_dir` (recursive), excluding `processed_dir`."""
    if not inbox_dir.exists():
        return []

    resolved_processed = processed_dir.resolve() if processed_dir is not None else None
    results: list[Path] = []
    for path in inbox_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        if resolved_processed is not None:
            try:
                path.resolve().relative_to(resolved_processed)
                continue  # Skip files already inside PROCESSED_DIR
            except ValueError:
                pass
        results.append(path)
    return sorted(results)


def _resolve_unique_destination(processed_dir: Path, file_name: str) -> Path:
    """Return a non-colliding destination path inside `processed_dir`."""
    candidate = processed_dir / file_name
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    numbered = processed_dir / f"{stem}_{stamp}{suffix}"
    counter = 1
    while numbered.exists():
        numbered = processed_dir / f"{stem}_{stamp}_{counter}{suffix}"
        counter += 1
    return numbered
