"""Core data schemas for developer activity records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import math
from typing import Any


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

        raw_ts_value = raw["timestamp"]
        if raw_ts_value is None or not str(raw_ts_value).strip():
            raise ValueError("timestamp must be a non-empty ISO-8601 string")

        raw_ts = str(raw_ts_value).strip().replace("Z", "+00:00")
        parsed_ts = datetime.fromisoformat(raw_ts)

        duration = float(raw["duration_minutes"])
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("duration_minutes must be a finite, non-negative number")

        return cls(
            session_id=str(raw["session_id"]),
            developer_id=str(raw["developer_id"]),
            timestamp=parsed_ts,
            duration_minutes=duration,
            activity_type=str(raw["activity_type"]).strip().lower(),
            context_switches=max(0, int(raw.get("context_switches", 0))),
            interruption_count=max(0, int(raw.get("interruption_count", 0))),
            notes=str(raw.get("notes", "")),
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
