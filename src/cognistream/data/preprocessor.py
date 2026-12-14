"""Reusable preprocessing and validation utilities for developer activity data."""

from __future__ import annotations

from typing import Iterable

from cognistream.data.models import ActivityRecord, DatasetSummary


def normalize_activity_records(records: Iterable[ActivityRecord]) -> list[ActivityRecord]:
    """Deduplicate by session_id and sort activity records chronologically."""
    unique_by_session: dict[str, ActivityRecord] = {}
    for record in records:
        unique_by_session[record.session_id] = record
    return sorted(unique_by_session.values(), key=lambda item: item.timestamp)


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
