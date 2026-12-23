"""Interactive session explorer helpers for the CogniStream Streamlit dashboard."""

from __future__ import annotations

from datetime import date, datetime, timezone
import math
from typing import Any, Mapping, Sequence

from cognistream.analytics import AnalyticsResult
from cognistream.data import ActivityRecord, sortable_timestamp

VALID_SESSION_SORT_FIELDS: tuple[str, ...] = (
    "timestamp",
    "duration_minutes",
    "interruption_count",
    "context_switches",
)

SESSION_TABLE_COLUMNS: tuple[str, ...] = (
    "session_id",
    "developer_id",
    "date_utc",
    "timestamp_utc",
    "activity_type",
    "duration_minutes",
    "interruption_count",
    "context_switches",
    "focus_score",
    "focus_level",
)

_ALL_OPTION_LABELS = {"", "all", "all developers", "all types", "all activity types"}
_MIN_UTC_DATETIME = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _safe_text(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return int(round(numeric))


def _safe_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    try:
        return sortable_timestamp(value)
    except (TypeError, ValueError):
        return None


def _is_all_filter(value: str | None) -> bool:
    if value is None:
        return True
    return value.strip().lower() in _ALL_OPTION_LABELS


def _index_focus_metrics(flow_result: AnalyticsResult | None) -> dict[str, Mapping[str, Any]]:
    """Map FlowStateAnalyzer session_breakdown items by session_id."""
    if flow_result is None or not isinstance(flow_result.metrics, Mapping):
        return {}
    breakdown = flow_result.metrics.get("session_breakdown")
    if not isinstance(breakdown, Sequence) or isinstance(breakdown, (str, bytes)):
        return {}

    indexed: dict[str, Mapping[str, Any]] = {}
    for item in breakdown:
        if not isinstance(item, Mapping):
            continue
        session_id = _safe_text(item.get("session_id"))
        if session_id and session_id not in indexed:
            indexed[session_id] = item
    return indexed


def build_session_explorer_rows(
    records: Sequence[ActivityRecord],
    flow_result: AnalyticsResult | None = None,
    *,
    developer_id: str | None = None,
    activity_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    sort_by: str = "duration_minutes",
    ascending: bool = False,
) -> list[dict[str, Any]]:
    """Filter, enrich with session-level focus metrics, and sort individual sessions.

    Handles empty datasets, missing timestamps/notes, and missing focus metrics safely
    without modifying the underlying ActivityRecord objects.
    """
    if sort_by not in VALID_SESSION_SORT_FIELDS:
        raise ValueError(
            f"Unsupported sort_by field '{sort_by}'. Expected one of {VALID_SESSION_SORT_FIELDS}."
        )

    dev_filter = None if _is_all_filter(developer_id) else _safe_text(developer_id, "unknown")
    type_filter = None if _is_all_filter(activity_type) else _safe_text(activity_type, "unknown")
    focus_by_session = _index_focus_metrics(flow_result)

    rows: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        session_id = _safe_text(getattr(record, "session_id", None)) or f"missing-session-{index + 1}"
        rec_dev = _safe_text(getattr(record, "developer_id", None), "unknown")
        rec_type = _safe_text(getattr(record, "activity_type", None), "unknown")
        rec_ts = _safe_timestamp(getattr(record, "timestamp", None))
        rec_date = rec_ts.date() if rec_ts is not None else None

        if dev_filter is not None and rec_dev != dev_filter:
            continue
        if type_filter is not None and rec_type != type_filter:
            continue
        if start_date is not None and (rec_date is None or rec_date < start_date):
            continue
        if end_date is not None and (rec_date is None or rec_date > end_date):
            continue

        duration = _safe_float(getattr(record, "duration_minutes", None))
        interruptions = _safe_int(getattr(record, "interruption_count", None))
        switches = _safe_int(getattr(record, "context_switches", None))
        notes = _safe_text(getattr(record, "notes", None))

        focus_entry = focus_by_session.get(session_id, {})
        focus_score = _safe_float(focus_entry.get("focus_score"))
        focus_level = _safe_text(focus_entry.get("focus_level"), "Unavailable")
        raw_uninterrupted = focus_entry.get("is_uninterrupted")
        is_uninterrupted = raw_uninterrupted if isinstance(raw_uninterrupted, bool) else None
        focus_explanation = _safe_text(
            focus_entry.get("explanation"),
            "Session-level focus metrics are unavailable for this record.",
        )

        rows.append(
            {
                "session_id": session_id,
                "developer_id": rec_dev,
                "date_utc": rec_date.isoformat() if rec_date is not None else "Unknown",
                "timestamp_utc": rec_ts.isoformat() if rec_ts is not None else "Unknown",
                "activity_type": rec_type,
                "duration_minutes": round(duration, 2) if duration is not None else None,
                "interruption_count": interruptions,
                "context_switches": switches,
                "focus_score": round(focus_score, 1) if focus_score is not None else None,
                "focus_level": focus_level,
                "is_uninterrupted": is_uninterrupted,
                "focus_explanation": focus_explanation,
                "notes": notes,
                "_sort_timestamp": rec_ts,
            }
        )

    def _primary_sort_value(row: Mapping[str, Any]) -> Any:
        if sort_by == "timestamp":
            ts = row.get("_sort_timestamp")
            return ts if ts is not None else _MIN_UTC_DATETIME
        val = row.get(sort_by)
        return val if val is not None else float("-inf")

    # Sort missing values last regardless of ascending/descending order for numeric fields,
    # and use deterministic tie-breakers when primary sort values match.
    def _sort_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
        ts = row.get("_sort_timestamp")
        ts_val = ts if ts is not None else _MIN_UTC_DATETIME
        if sort_by == "timestamp":
            return (ts is None, ts_val, row["session_id"])
        raw_val = row.get(sort_by)
        return (raw_val is None, _primary_sort_value(row), ts_val, row["session_id"])

    if ascending:
        rows.sort(key=_sort_key)
    else:
        non_missing = [r for r in rows if (r.get("_sort_timestamp") if sort_by == "timestamp" else r.get(sort_by)) is not None]
        missing = [r for r in rows if (r.get("_sort_timestamp") if sort_by == "timestamp" else r.get(sort_by)) is None]
        non_missing.sort(key=_primary_sort_value, reverse=True)
        rows = non_missing + missing

    for row in rows:
        row.pop("_sort_timestamp", None)
    return rows


def build_session_table_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Project explorer rows into structured table columns for display."""
    return [{column: row.get(column) for column in SESSION_TABLE_COLUMNS} for row in rows]


def get_session_detail(
    rows: Sequence[Mapping[str, Any]],
    session_id: str | None,
) -> dict[str, Any] | None:
    """Return full structured details for a selected session ID, or None if unavailable."""
    target = _safe_text(session_id)
    if not target or not rows:
        return None
    for row in rows:
        if _safe_text(row.get("session_id")) == target:
            detail = dict(row)
            detail["notes_display"] = detail.get("notes") or "No notes recorded."
            detail["has_focus_metrics"] = detail.get("focus_score") is not None
            return detail
    return None
