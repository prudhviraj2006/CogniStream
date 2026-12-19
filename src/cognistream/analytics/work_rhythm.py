"""Rule-based work rhythm analytics module (UTC-normalized)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records, sortable_timestamp

WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

TIME_PERIODS: tuple[tuple[str, str, range], ...] = (
    ("Night", "00:00–05:59 UTC", range(0, 6)),
    ("Morning", "06:00–11:59 UTC", range(6, 12)),
    ("Afternoon", "12:00–17:59 UTC", range(12, 18)),
    ("Evening", "18:00–23:59 UTC", range(18, 24)),
)

WORK_RHYTHM_DISCLAIMER = (
    "Work rhythm metrics summarize recorded activity timestamps normalized to UTC "
    "(naive timestamps are treated as UTC; offset-aware timestamps are converted to UTC). "
    "They describe logged timing patterns only and do not infer sleep patterns, health "
    "conditions, or personal wellbeing."
)


def _period_for_hour(hour: int) -> str:
    """Return the time-of-day period name for a UTC hour (0-23)."""
    for name, _, hour_range in TIME_PERIODS:
        if hour in hour_range:
            return name
    return "Night"


def _empty_rhythm_summary() -> dict[str, Any]:
    """Return a zeroed rhythm summary structure for empty datasets."""
    return {
        "session_count": 0,
        "total_minutes": 0.0,
        "active_days": 0,
        "calendar_days": 0,
        "missing_days_count": 0,
        "date_range": None,
        "hourly_summary": [
            {
                "hour": h,
                "label": f"{h:02d}:00",
                "session_count": 0,
                "total_minutes": 0.0,
                "average_session_duration_minutes": 0.0,
                "uninterrupted_sessions": 0,
                "uninterrupted_minutes": 0.0,
            }
            for h in range(24)
        ],
        "weekday_summary": [
            {
                "weekday": day_name,
                "weekday_index": idx,
                "session_count": 0,
                "total_minutes": 0.0,
                "average_session_duration_minutes": 0.0,
                "uninterrupted_sessions": 0,
                "uninterrupted_minutes": 0.0,
                "active_dates_count": 0,
            }
            for idx, day_name in enumerate(WEEKDAY_NAMES)
        ],
        "time_period_summary": [
            {
                "period": name,
                "hours_utc": hours_label,
                "session_count": 0,
                "total_minutes": 0.0,
                "uninterrupted_sessions": 0,
                "uninterrupted_minutes": 0.0,
                "uninterrupted_session_ratio": 0.0,
            }
            for name, hours_label, _ in TIME_PERIODS
        ],
        "minutes_by_hour": {f"{h:02d}:00": 0.0 for h in range(24)},
        "minutes_by_weekday": {day_name: 0.0 for day_name in WEEKDAY_NAMES},
        "peak_activity_hours": [],
        "peak_hour_label": None,
        "most_active_weekdays": [],
        "most_active_weekday": None,
    }


def _summarize_rhythm(
    records: Sequence[ActivityRecord],
    min_flow_session_minutes: int,
) -> dict[str, Any]:
    """Compute UTC hourly, weekday, and time-period distributions for a record collection."""
    if not records:
        return _empty_rhythm_summary()

    hour_buckets: dict[int, dict[str, Any]] = {
        h: {"count": 0, "minutes": 0.0, "unint_count": 0, "unint_minutes": 0.0}
        for h in range(24)
    }
    weekday_buckets: dict[int, dict[str, Any]] = {
        idx: {
            "count": 0,
            "minutes": 0.0,
            "unint_count": 0,
            "unint_minutes": 0.0,
            "dates": set(),
        }
        for idx in range(7)
    }
    period_buckets: dict[str, dict[str, Any]] = {
        name: {"count": 0, "minutes": 0.0, "unint_count": 0, "unint_minutes": 0.0}
        for name, _, _ in TIME_PERIODS
    }
    active_dates: set[date] = set()

    for record in records:
        utc_ts = sortable_timestamp(record.timestamp)
        day_val = utc_ts.date()
        hour = utc_ts.hour
        weekday_idx = utc_ts.weekday()
        period_name = _period_for_hour(hour)
        duration = float(record.duration_minutes)
        is_uninterrupted = (
            record.interruption_count == 0 and duration >= min_flow_session_minutes
        )

        active_dates.add(day_val)

        hb = hour_buckets[hour]
        hb["count"] += 1
        hb["minutes"] += duration

        wb = weekday_buckets[weekday_idx]
        wb["count"] += 1
        wb["minutes"] += duration
        wb["dates"].add(day_val)

        pb = period_buckets[period_name]
        pb["count"] += 1
        pb["minutes"] += duration

        if is_uninterrupted:
            hb["unint_count"] += 1
            hb["unint_minutes"] += duration
            wb["unint_count"] += 1
            wb["unint_minutes"] += duration
            pb["unint_count"] += 1
            pb["unint_minutes"] += duration

    hourly_summary = []
    for h in range(24):
        hb = hour_buckets[h]
        count = hb["count"]
        mins = round(hb["minutes"], 2)
        hourly_summary.append(
            {
                "hour": h,
                "label": f"{h:02d}:00",
                "session_count": count,
                "total_minutes": mins,
                "average_session_duration_minutes": round(mins / count, 2) if count else 0.0,
                "uninterrupted_sessions": hb["unint_count"],
                "uninterrupted_minutes": round(hb["unint_minutes"], 2),
            }
        )

    weekday_summary = []
    for idx, day_name in enumerate(WEEKDAY_NAMES):
        wb = weekday_buckets[idx]
        count = wb["count"]
        mins = round(wb["minutes"], 2)
        weekday_summary.append(
            {
                "weekday": day_name,
                "weekday_index": idx,
                "session_count": count,
                "total_minutes": mins,
                "average_session_duration_minutes": round(mins / count, 2) if count else 0.0,
                "uninterrupted_sessions": wb["unint_count"],
                "uninterrupted_minutes": round(wb["unint_minutes"], 2),
                "active_dates_count": len(wb["dates"]),
            }
        )

    time_period_summary = []
    for name, hours_label, _ in TIME_PERIODS:
        pb = period_buckets[name]
        count = pb["count"]
        time_period_summary.append(
            {
                "period": name,
                "hours_utc": hours_label,
                "session_count": count,
                "total_minutes": round(pb["minutes"], 2),
                "uninterrupted_sessions": pb["unint_count"],
                "uninterrupted_minutes": round(pb["unint_minutes"], 2),
                "uninterrupted_session_ratio": (
                    round(pb["unint_count"] / count, 2) if count else 0.0
                ),
            }
        )

    max_hour_minutes = max(item["total_minutes"] for item in hourly_summary)
    peak_hours = [
        {
            "hour": item["hour"],
            "label": item["label"],
            "total_minutes": item["total_minutes"],
            "session_count": item["session_count"],
        }
        for item in hourly_summary
        if max_hour_minutes > 0 and item["total_minutes"] == max_hour_minutes
    ]
    peak_hour_label = (
        ", ".join(f"{item['label']} UTC" for item in peak_hours) if peak_hours else None
    )

    max_weekday_minutes = max(item["total_minutes"] for item in weekday_summary)
    most_active_weekdays = [
        {
            "weekday": item["weekday"],
            "total_minutes": item["total_minutes"],
            "session_count": item["session_count"],
        }
        for item in weekday_summary
        if max_weekday_minutes > 0 and item["total_minutes"] == max_weekday_minutes
    ]
    most_active_weekday = (
        ", ".join(item["weekday"] for item in most_active_weekdays)
        if most_active_weekdays
        else None
    )

    sorted_dates = sorted(active_dates)
    calendar_days = (sorted_dates[-1] - sorted_dates[0]).days + 1
    missing_days_count = calendar_days - len(sorted_dates)

    return {
        "session_count": len(records),
        "total_minutes": round(sum(float(r.duration_minutes) for r in records), 2),
        "active_days": len(sorted_dates),
        "calendar_days": calendar_days,
        "missing_days_count": missing_days_count,
        "date_range": {
            "start": sorted_dates[0].isoformat(),
            "end": sorted_dates[-1].isoformat(),
        },
        "hourly_summary": hourly_summary,
        "weekday_summary": weekday_summary,
        "time_period_summary": time_period_summary,
        "minutes_by_hour": {item["label"]: item["total_minutes"] for item in hourly_summary},
        "minutes_by_weekday": {
            item["weekday"]: item["total_minutes"] for item in weekday_summary
        },
        "peak_activity_hours": peak_hours,
        "peak_hour_label": peak_hour_label,
        "most_active_weekdays": most_active_weekdays,
        "most_active_weekday": most_active_weekday,
    }


class WorkRhythmAnalyzer(BaseAnalyzer):
    """Analyzes UTC hourly, weekday, and time-of-day activity rhythms per dataset and developer."""

    name = "work_rhythm"

    def __init__(self, min_flow_session_minutes: int = 25) -> None:
        if min_flow_session_minutes <= 0:
            raise ValueError("min_flow_session_minutes must be positive")
        self.min_flow_session_minutes = min_flow_session_minutes

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Analyze activity distribution by UTC hour, weekday, and uninterrupted time period."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            empty = _empty_rhythm_summary()
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "timezone_standard": "UTC",
                    "min_flow_session_minutes": self.min_flow_session_minutes,
                    "input_record_count": len(records),
                    "total_valid_sessions": 0,
                    "skipped_invalid_records": len(invalid_reasons),
                    "developer_count": 0,
                    "developer_ids": [],
                    **empty,
                    "developer_rhythms": {},
                    "methodology_disclaimer": WORK_RHYTHM_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Insufficient valid records for work rhythm analysis. {WORK_RHYTHM_DISCLAIMER}",
            )

        overall = _summarize_rhythm(valid_records, self.min_flow_session_minutes)

        by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in valid_records:
            dev_id = (record.developer_id or "").strip() or "unknown"
            by_developer[dev_id].append(record)

        developer_ids = sorted(by_developer.keys())
        developer_rhythms = {
            dev_id: _summarize_rhythm(by_developer[dev_id], self.min_flow_session_minutes)
            for dev_id in developer_ids
        }

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "timezone_standard": "UTC",
                "min_flow_session_minutes": self.min_flow_session_minutes,
                "input_record_count": len(records),
                "total_valid_sessions": len(valid_records),
                "skipped_invalid_records": len(invalid_reasons),
                "developer_count": len(developer_ids),
                "developer_ids": developer_ids,
                **overall,
                "developer_rhythms": developer_rhythms,
                "methodology_disclaimer": WORK_RHYTHM_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=WORK_RHYTHM_DISCLAIMER,
        )
