"""Reusable preprocessing and validation utilities for developer activity data."""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Iterable

from cognistream.data.models import ActivityRecord, DatasetSummary

VALID_DUPLICATE_STRATEGIES = ("keep_last", "keep_first", "error")


def detect_duplicate_session_ids(records: Iterable[ActivityRecord]) -> dict[str, list[int]]:
    """Return a mapping of duplicated session_ids to their 0-based input indices."""
    occurrences: dict[str, list[int]] = {}
    for index, record in enumerate(records):
        if not isinstance(record, ActivityRecord):
            continue
        occurrences.setdefault(record.session_id, []).append(index)
    return {
        session_id: indices
        for session_id, indices in occurrences.items()
        if len(indices) > 1
    }


def sortable_timestamp(timestamp: datetime) -> datetime:
    """Normalize a datetime to UTC-aware so mixed naive/aware values compare safely."""
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _validate_record(record: object) -> str | None:
    """Return a validation error description if an activity record is incomplete or invalid."""
    if not isinstance(record, ActivityRecord):
        return "Record is not an ActivityRecord instance."
    if not record.session_id or not str(record.session_id).strip():
        return "Missing session_id."
    if not record.activity_type or not str(record.activity_type).strip():
        return f"Session '{record.session_id}': missing activity_type."
    if not isinstance(record.timestamp, datetime):
        return f"Session '{record.session_id}': missing or invalid timestamp."
    if (
        not isinstance(record.duration_minutes, (int, float))
        or isinstance(record.duration_minutes, bool)
        or not math.isfinite(record.duration_minutes)
        or record.duration_minutes <= 0
    ):
        return f"Session '{record.session_id}': duration_minutes must be finite and > 0."
    if record.context_switches < 0 or record.interruption_count < 0:
        return f"Session '{record.session_id}': negative switch or interruption count."
    return None


def partition_valid_records(
    records: Iterable[ActivityRecord],
) -> tuple[list[ActivityRecord], list[str]]:
    """Split input records into chronologically sorted valid records and invalid-record reasons."""
    valid: list[ActivityRecord] = []
    reasons: list[str] = []

    for index, record in enumerate(records):
        error = _validate_record(record)
        if error is not None:
            reasons.append(f"Record #{index}: {error}")
            continue
        valid.append(record)

    valid.sort(key=lambda item: sortable_timestamp(item.timestamp))
    return valid, reasons


def normalize_activity_records(
    records: Iterable[ActivityRecord],
    *,
    duplicate_strategy: str = "keep_last",
) -> list[ActivityRecord]:
    """Deduplicate by session_id using an explicit strategy and sort chronologically.

    Supported ``duplicate_strategy`` values:
    - ``"keep_last"`` (default): keeps the latest record when a ``session_id`` repeats.
    - ``"keep_first"``: keeps the first record when a ``session_id`` repeats.
    - ``"error"``: raises ``ValueError`` if any duplicate ``session_id`` is present.
    """
    if duplicate_strategy not in VALID_DUPLICATE_STRATEGIES:
        raise ValueError(
            f"Unsupported duplicate_strategy '{duplicate_strategy}'. "
            f"Expected one of: {', '.join(VALID_DUPLICATE_STRATEGIES)}."
        )

    valid_timestamp_records = [
        record
        for record in records
        if isinstance(record, ActivityRecord) and isinstance(record.timestamp, datetime)
    ]

    if duplicate_strategy == "error":
        duplicates = detect_duplicate_session_ids(valid_timestamp_records)
        if duplicates:
            dup_list = ", ".join(sorted(duplicates.keys()))
            raise ValueError(f"Duplicate session_id(s) detected: {dup_list}")

    unique_by_session: dict[str, ActivityRecord] = {}
    for record in valid_timestamp_records:
        if duplicate_strategy == "keep_first" and record.session_id in unique_by_session:
            continue
        unique_by_session[record.session_id] = record

    return sorted(unique_by_session.values(), key=lambda item: sortable_timestamp(item.timestamp))


def summarize_records(records: Iterable[ActivityRecord]) -> DatasetSummary:
    """Compute basic descriptive totals for a collection of activity records."""
    items = list(records)
    total_minutes = round(sum(item.duration_minutes for item in items), 2)
    activity_types = tuple(sorted({item.activity_type for item in items}))
    return DatasetSummary(
        record_count=len(items),
        total_duration_minutes=total_minutes,
        activity_types=activity_types,
    )
