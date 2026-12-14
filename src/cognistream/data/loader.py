"""Data ingestion and persistence helpers for developer activity records."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

from cognistream.data.models import ActivityRecord


def load_activity_records(source_path: Path) -> list[ActivityRecord]:
    """Load developer activity records from a JSON or CSV file."""
    if not source_path.exists():
        raise FileNotFoundError(f"Activity data file not found: {source_path}")

    suffix = source_path.suffix.lower()
    if suffix == ".json":
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("JSON activity file must contain a list of records")
        return [ActivityRecord.from_dict(item) for item in payload]

    if suffix == ".csv":
        with source_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            return [ActivityRecord.from_dict(row) for row in reader]

    raise ValueError(f"Unsupported activity file format: {suffix}")


def save_processed_records(records: Iterable[ActivityRecord], target_path: Path) -> Path:
    """Persist normalized activity records to a JSON file."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = [record.to_dict() for record in records]
    target_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")
    return target_path
