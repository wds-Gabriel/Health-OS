"""Base parser protocol and resilient CSV/JSON/date/number utilities."""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from datetime import date, datetime, time
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from src.ingestion.schemas import DataSource, ParsedBundle

DATETIME_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y.%m.%d %H:%M:%S",
    "%Y.%m.%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%Y-%m-%d",
    "%Y.%m.%d",
    "%d/%m/%Y",
    "%Y/%m/%d",
)

DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y.%m.%d",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%m/%d/%Y",
)

_UNIT_SUFFIX_RE = re.compile(r"\s*(kg|lbs|%|kcal|cal|bpm|min|mins|h|hrs?)\s*$", re.IGNORECASE)
_PARENS_RE = re.compile(r"\([^)]*\)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


class BaseParser(Protocol):
    """Protocol implemented by all file-format parsers."""

    source_name: DataSource

    def parse(self, content: bytes, file_name: str, tz: ZoneInfo) -> ParsedBundle:
        """Parse raw file bytes into a normalized ParsedBundle."""
        ...


def normalize_header(raw: str) -> str:
    """Normalize column names (remove BOM, accents, unit parens, normalize separators)."""
    cleaned = raw.lstrip("\ufeff").strip()
    cleaned = _PARENS_RE.sub("", cleaned)
    decomposed = unicodedata.normalize("NFKD", cleaned)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    normalized = _NON_ALNUM_RE.sub("_", ascii_only.lower()).strip("_")
    return normalized


def normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of `row` with normalized keys."""
    return {
        normalize_header(str(k)): v
        for k, v in row.items()
        if k is not None and str(k).strip() != ""
    }


def extract_field(normalized_row: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    """Return the first non-empty value matching any alias in `normalized_row`."""
    for alias in aliases:
        if alias in normalized_row:
            val = normalized_row[alias]
            if val is not None and str(val).strip() != "":
                return val
    return None


def parse_float(value: Any) -> float | None:
    """Parse floats tolerantly (handles pt-BR decimal comma and unit suffixes)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text.lower() in {"na", "n/a", "null", "none", "-", "--", "nan"}:
        return None
    text = _UNIT_SUFFIX_RE.sub("", text).strip()
    # Handle pt-BR numbers like "1.234,56" or "79,4"
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_int(value: Any) -> int | None:
    """Parse integers tolerantly."""
    parsed = parse_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def parse_datetime_flexible(value: Any, tz: ZoneInfo) -> datetime | None:
    """Parse timestamps across ISO-8601, pt-BR, US, and epoch formats."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=tz)
    if isinstance(value, date):
        return datetime.combine(value, time(0, 0), tzinfo=tz)
    if isinstance(value, (int, float)):
        epoch = float(value)
        if epoch > 1e12:
            epoch /= 1000.0
        return datetime.fromtimestamp(epoch, tz=tz)

    text = str(value).strip()
    if not text:
        return None

    # Numeric string epoch
    if text.isdigit() and len(text) in {10, 13}:
        epoch = float(text)
        if len(text) == 13:
            epoch /= 1000.0
        return datetime.fromtimestamp(epoch, tz=tz)

    # ISO-8601 first (supports trailing Z and offsets)
    try:
        iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        dt = datetime.fromisoformat(iso_candidate)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=tz)
    except ValueError:
        pass

    for fmt in DATETIME_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=tz)
        except ValueError:
            continue

    return None


def parse_date_flexible(value: Any, tz: ZoneInfo) -> date | None:
    """Parse a date from date strings or full timestamps."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.astimezone(tz).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip()
    if not text:
        return None

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    dt = parse_datetime_flexible(text, tz)
    return dt.astimezone(tz).date() if dt is not None else None


def decode_text(content: bytes) -> str:
    """Decode bytes using UTF-8 with BOM support and Latin-1 fallback."""
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def decode_csv_rows(content: bytes) -> list[dict[str, str]]:
    """Decode CSV content supporting comma or semicolon delimiters."""
    text = decode_text(content)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    sample = "\n".join(lines[:5])
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return [dict(row) for row in reader]


def decode_json_payload(content: bytes) -> Any:
    """Decode JSON bytes into native Python objects."""
    return json.loads(decode_text(content))
