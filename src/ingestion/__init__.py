"""Ingestion module exports."""

from src.ingestion.detector import detect_source
from src.ingestion.pipeline import IngestionService
from src.ingestion.schemas import (
    ActivityLogRecord,
    BodyMetricRecord,
    CalendarEventRecord,
    DataSource,
    IngestionSummary,
    ParsedBundle,
    ParseErrorItem,
    SleepLogRecord,
    TaskRecord,
)

__all__ = [
    "ActivityLogRecord",
    "BodyMetricRecord",
    "CalendarEventRecord",
    "DataSource",
    "IngestionService",
    "IngestionSummary",
    "ParseErrorItem",
    "ParsedBundle",
    "SleepLogRecord",
    "TaskRecord",
    "detect_source",
]
