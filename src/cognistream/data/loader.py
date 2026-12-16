"""Data ingestion and persistence helpers for developer activity records."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Iterable

from cognistream.data.models import ActivityRecord


def load_activity_records_from_text(content: str, file_format: str) -> list[ActivityRecord]:
    """Parse developer activity records from raw JSON or CSV text."""
    normalized_format = file_format.lower().lstrip(".")
    if normalized_format == "json":
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON syntax: {exc.msg} (line {exc.lineno})") from exc
        if not isinstance(payload, list):
            raise ValueError("JSON activity file must contain a list of records")
        records: list[ActivityRecord] = []
        for idx, item in enumerate(payload):
            if not isinstance(item, dict):
                raise ValueError(f"Record #{idx + 1} must be a JSON object")
            try:
                records.append(ActivityRecord.from_dict(item))
            except ValueError as exc:
                raise ValueError(f"Record #{idx + 1}: {exc}") from exc
        return records

    if normalized_format == "csv":
        handle = io.StringIO(content)
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV activity file is missing a header row")
        records = []
        for row_num, row in enumerate(reader, start=2):
            try:
                records.append(ActivityRecord.from_dict(row))
            except ValueError as exc:
                raise ValueError(f"CSV row {row_num}: {exc}") from exc
        return records

    raise ValueError(f"Unsupported activity file format: .{normalized_format}")


def load_activity_records(source_path: Path) -> list[ActivityRecord]:
    """Load developer activity records from a JSON or CSV file."""
    if not source_path.exists():
        raise FileNotFoundError(f"Activity data file not found: {source_path}")

    content = source_path.read_text(encoding="utf-8")
    return load_activity_records_from_text(content, source_path.suffix)


def save_processed_records(records: Iterable[ActivityRecord], target_path: Path) -> Path:
    """Persist normalized activity records to a JSON file."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [record.to_dict() for record in records]
    target_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")
    return target_path
