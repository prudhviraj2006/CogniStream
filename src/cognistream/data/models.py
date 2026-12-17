"""Core data schemas for developer activity records."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import math
from typing import Any


def _parse_non_negative_int(value: Any, field_name: str) -> int:
    """Parse an optional integer field strictly without silently clamping negative values."""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a non-negative integer")
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return 0
        try:
            parsed = int(stripped)
        except ValueError as exc:
            raise ValueError(f"{field_name} must be a non-negative integer") from exc
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
            raise ValueError(f"{field_name} must be a non-negative integer")
        parsed = int(value)
    else:
        raise ValueError(f"{field_name} must be a non-negative integer")

    if parsed < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return parsed


@dataclass(frozen=True)
class ActivityRecord:
    """Represents a single developer work or activity interval."""

    session_id: str
    developer_id: str
    timestamp: datetime
    duration_minutes: float
    activity_type: str
    context_switches: int = 0
    interruption_count: int = 0
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ActivityRecord":
        """Construct and validate an ActivityRecord from a dictionary."""
        required_keys = ("session_id", "developer_id", "timestamp", "duration_minutes", "activity_type")
        missing = [key for key in required_keys if key not in raw]
        if missing:
            raise ValueError(f"Missing required activity fields: {', '.join(missing)}")

        session_id = "" if raw["session_id"] is None else str(raw["session_id"]).strip()
        if not session_id:
            raise ValueError("session_id must be a non-empty string")

        developer_id = "" if raw["developer_id"] is None else str(raw["developer_id"]).strip()
        if not developer_id:
            raise ValueError("developer_id must be a non-empty string")

        activity_type = "" if raw["activity_type"] is None else str(raw["activity_type"]).strip().lower()
        if not activity_type:
            raise ValueError("activity_type must be a non-empty string")

        raw_ts_value = raw["timestamp"]
        if raw_ts_value is None or not str(raw_ts_value).strip():
            raise ValueError("timestamp must be a non-empty ISO-8601 string")

        raw_ts = str(raw_ts_value).strip().replace("Z", "+00:00")
        try:
            parsed_ts = datetime.fromisoformat(raw_ts)
        except ValueError as exc:
            raise ValueError(
                f"Invalid timestamp '{raw_ts_value}': expected ISO-8601 format"
            ) from exc

        raw_duration = raw["duration_minutes"]
        if isinstance(raw_duration, bool) or raw_duration is None or str(raw_duration).strip() == "":
            raise ValueError("duration_minutes must be a finite, non-negative number")
        try:
            duration = float(raw_duration)
        except (TypeError, ValueError) as exc:
            raise ValueError("duration_minutes must be a finite, non-negative number") from exc
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("duration_minutes must be a finite, non-negative number")

        context_switches = _parse_non_negative_int(
            raw.get("context_switches"), "context_switches"
        )
        interruption_count = _parse_non_negative_int(
            raw.get("interruption_count"), "interruption_count"
        )
        raw_notes = raw.get("notes")
        notes = "" if raw_notes is None else str(raw_notes).strip()

        return cls(
            session_id=session_id,
            developer_id=developer_id,
            timestamp=parsed_ts,
            duration_minutes=duration,
            activity_type=activity_type,
            context_switches=context_switches,
            interruption_count=interruption_count,
            notes=notes,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the record to a JSON-compatible dictionary."""
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return data


@dataclass(frozen=True)
class DatasetSummary:
    """Basic structural summary of a loaded activity dataset."""

    record_count: int
    total_duration_minutes: float
    activity_types: tuple[str, ...]


@dataclass(frozen=True)
class IngestionValidationReport:
    """Structured result of validating and ingesting an activity dataset."""

    valid_records: list[ActivityRecord] = field(default_factory=list)
    normalized_records: list[ActivityRecord] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duplicate_session_ids: tuple[str, ...] = ()
    duplicate_occurrences: dict[str, int] = field(default_factory=dict)
    duplicate_strategy: str = "keep_last"
    total_rows_seen: int = 0
    empty_rows_skipped: int = 0

    @property
    def has_errors(self) -> bool:
        """Return True if any record-level or file-level validation errors were recorded."""
        return len(self.errors) > 0
