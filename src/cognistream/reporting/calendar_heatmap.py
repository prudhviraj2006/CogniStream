"""Daily activity calendar heatmap aggregation and intensity classification."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records, sortable_timestamp

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
INTENSITY_LABELS = {
    0: "No Activity",
    1: "Low",
    2: "Medium",
    3: "High",
}


def classify_activity_intensity(
    total_minutes: float,
    low_max_minutes: float = 60.0,
    high_min_minutes: float = 180.0,
) -> tuple[int, str]:
    """Map daily working duration (minutes) to an intensity score (0-3) and label."""
    if low_max_minutes <= 0:
        raise ValueError("low_max_minutes must be positive")
    if high_min_minutes <= low_max_minutes:
        raise ValueError("high_min_minutes must exceed low_max_minutes")

    if total_minutes <= 0.0:
        return 0, INTENSITY_LABELS[0]
    if total_minutes < low_max_minutes:
        return 1, INTENSITY_LABELS[1]
    if total_minutes < high_min_minutes:
        return 2, INTENSITY_LABELS[2]
    return 3, INTENSITY_LABELS[3]


def build_calendar_heatmap_data(
    records: Sequence[ActivityRecord],
    *,
    developer_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    low_max_minutes: float = 60.0,
    high_min_minutes: float = 180.0,
) -> dict[str, Any]:
    """Aggregate valid ActivityRecord objects into a calendar grid (ISO weeks x weekdays)."""
    if low_max_minutes <= 0:
        raise ValueError("low_max_minutes must be positive")
    if high_min_minutes <= low_max_minutes:
        raise ValueError("high_min_minutes must exceed low_max_minutes")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValueError("start_date cannot be after end_date")

    valid_records, invalid_reasons = partition_valid_records(records)
    available_developers = sorted(
        {(r.developer_id or "").strip() or "unknown" for r in valid_records}
    )

    if developer_id is not None and developer_id != "All Developers":
        target_dev = developer_id.strip()
        scoped_records = [
            r
            for r in valid_records
            if ((r.developer_id or "").strip() or "unknown") == target_dev
        ]
    else:
        scoped_records = valid_records

    if start_date is not None or end_date is not None:
        scoped_records = [
            r
            for r in scoped_records
            if (start_date is None or sortable_timestamp(r.timestamp).date() >= start_date)
            and (end_date is None or sortable_timestamp(r.timestamp).date() <= end_date)
        ]

    if not scoped_records and (start_date is None or end_date is None):
        return {
            "status": "empty",
            "developer_filter": developer_id or "All Developers",
            "available_developers": available_developers,
            "date_range": None,
            "total_calendar_days": 0,
            "active_days": 0,
            "zero_activity_days": 0,
            "intensity_counts": {label: 0 for label in INTENSITY_LABELS.values()},
            "thresholds": {
                "low_max_minutes": low_max_minutes,
                "high_min_minutes": high_min_minutes,
            },
            "daily_entries": {},
            "week_labels": [],
            "weekday_labels": list(WEEKDAY_LABELS),
            "z_matrix": [],
            "hover_matrix": [],
            "skipped_invalid_records": len(invalid_reasons),
        }

    if start_date is not None and end_date is not None:
        span_start, span_end = start_date, end_date
    else:
        observed_dates = [sortable_timestamp(r.timestamp).date() for r in scoped_records]
        span_start = start_date or min(observed_dates)
        span_end = end_date or max(observed_dates)

    # Align calendar grid to Monday..Sunday weeks covering [span_start, span_end]
    grid_start = span_start - timedelta(days=span_start.weekday())
    grid_end = span_end + timedelta(days=(6 - span_end.weekday()))

    grouped: dict[date, list[ActivityRecord]] = defaultdict(list)
    for record in scoped_records:
        grouped[sortable_timestamp(record.timestamp).date()].append(record)

    daily_entries: dict[str, dict[str, Any]] = {}
    intensity_counts = {label: 0 for label in INTENSITY_LABELS.values()}
    active_days = 0
    zero_days = 0

    total_span_days = (span_end - span_start).days + 1
    for offset in range(total_span_days):
        day_val = span_start + timedelta(days=offset)
        day_records = grouped.get(day_val, [])
        total_minutes = round(sum(float(r.duration_minutes) for r in day_records), 2)
        score, level = classify_activity_intensity(
            total_minutes,
            low_max_minutes=low_max_minutes,
            high_min_minutes=high_min_minutes,
        )
        intensity_counts[level] += 1
        if day_records:
            active_days += 1
        else:
            zero_days += 1

        by_type: dict[str, float] = defaultdict(float)
        dev_ids: set[str] = set()
        session_items: list[dict[str, Any]] = []
        for rec in day_records:
            by_type[rec.activity_type] += float(rec.duration_minutes)
            dev_ids.add((rec.developer_id or "").strip() or "unknown")
            session_items.append(
                {
                    "session_id": rec.session_id,
                    "developer_id": (rec.developer_id or "").strip() or "unknown",
                    "activity_type": rec.activity_type,
                    "duration_minutes": round(float(rec.duration_minutes), 2),
                    "context_switches": rec.context_switches,
                    "interruption_count": rec.interruption_count,
                }
            )

        day_key = day_val.isoformat()
        daily_entries[day_key] = {
            "date": day_key,
            "weekday": day_val.strftime("%A"),
            "total_minutes": total_minutes,
            "session_count": len(day_records),
            "intensity_score": score,
            "intensity_level": level,
            "minutes_by_activity_type": {
                k: round(v, 2) for k, v in sorted(by_type.items())
            },
            "developer_ids": sorted(dev_ids),
            "sessions": session_items,
        }

    # Build 7 (weekdays) x W (weeks) matrices for calendar heatmap rendering
    total_grid_days = (grid_end - grid_start).days + 1
    num_weeks = total_grid_days // 7
    week_labels = [
        (grid_start + timedelta(weeks=w)).isoformat() for w in range(num_weeks)
    ]
    z_matrix: list[list[int | None]] = [[None for _ in range(num_weeks)] for _ in range(7)]
    hover_matrix: list[list[str]] = [["" for _ in range(num_weeks)] for _ in range(7)]

    for w in range(num_weeks):
        for wd in range(7):
            cell_date = grid_start + timedelta(days=(w * 7 + wd))
            cell_key = cell_date.isoformat()
            if cell_date < span_start or cell_date > span_end:
                z_matrix[wd][w] = None
                hover_matrix[wd][w] = f"{cell_key} (outside selected range)"
            else:
                entry = daily_entries[cell_key]
                z_matrix[wd][w] = int(entry["intensity_score"])
                hover_matrix[wd][w] = (
                    f"Date: {cell_key} ({entry['weekday']})<br>"
                    f"Duration: {entry['total_minutes']:.1f} min<br>"
                    f"Sessions: {entry['session_count']}<br>"
                    f"Intensity: {entry['intensity_level']}"
                )

    return {
        "status": "ready" if scoped_records else "empty",
        "developer_filter": developer_id or "All Developers",
        "available_developers": available_developers,
        "date_range": {"start": span_start.isoformat(), "end": span_end.isoformat()},
        "total_calendar_days": total_span_days,
        "active_days": active_days,
        "zero_activity_days": zero_days,
        "intensity_counts": intensity_counts,
        "thresholds": {
            "low_max_minutes": low_max_minutes,
            "high_min_minutes": high_min_minutes,
        },
        "daily_entries": daily_entries,
        "week_labels": week_labels,
        "weekday_labels": list(WEEKDAY_LABELS),
        "z_matrix": z_matrix,
        "hover_matrix": hover_matrix,
        "skipped_invalid_records": len(invalid_reasons),
    }


def get_calendar_day_summary(
    calendar_data: Mapping[str, Any],
    selected_date: date | str,
) -> dict[str, Any]:
    """Return the activity summary for a specific date, handling missing/zero days safely."""
    date_key = selected_date.isoformat() if isinstance(selected_date, date) else str(selected_date)
    entries = calendar_data.get("daily_entries") or {}
    if date_key in entries:
        return dict(entries[date_key])

    parsed = date.fromisoformat(date_key)
    return {
        "date": date_key,
        "weekday": parsed.strftime("%A"),
        "total_minutes": 0.0,
        "session_count": 0,
        "intensity_score": 0,
        "intensity_level": INTENSITY_LABELS[0],
        "minutes_by_activity_type": {},
        "developer_ids": [],
        "sessions": [],
    }
