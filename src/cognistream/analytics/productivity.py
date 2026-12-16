"""Rule-based productivity trend analysis module."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records, sortable_timestamp

_MAX_ENUMERATED_GAP_DAYS = 366


def _summarize_developer_records(records: Sequence[ActivityRecord]) -> dict[str, Any]:
    """Compute chronological daily and activity-type summaries for a single record collection."""
    minutes_by_type: dict[str, float] = defaultdict(float)
    daily_buckets: dict[date, dict[str, Any]] = {}

    for record in records:
        utc_ts = sortable_timestamp(record.timestamp)
        day_key = utc_ts.date()
        duration = float(record.duration_minutes)

        minutes_by_type[record.activity_type] += duration

        bucket = daily_buckets.setdefault(
            day_key,
            {
                "total_minutes": 0.0,
                "session_count": 0,
                "minutes_by_activity_type": defaultdict(float),
            },
        )
        bucket["total_minutes"] += duration
        bucket["session_count"] += 1
        bucket["minutes_by_activity_type"][record.activity_type] += duration

    sorted_days = sorted(daily_buckets.keys())
    daily_summaries: list[dict[str, Any]] = []
    minutes_by_date_and_type: dict[str, dict[str, float]] = {}

    for day in sorted_days:
        bucket = daily_buckets[day]
        day_str = day.isoformat()
        day_types = {
            activity: round(val, 2)
            for activity, val in sorted(bucket["minutes_by_activity_type"].items())
        }
        minutes_by_date_and_type[day_str] = day_types
        daily_summaries.append(
            {
                "date": day_str,
                "total_minutes": round(bucket["total_minutes"], 2),
                "session_count": bucket["session_count"],
                "minutes_by_activity_type": day_types,
            }
        )

    total_minutes = round(sum(minutes_by_type.values()), 2)
    active_days = len(sorted_days)
    average_daily_minutes = round(total_minutes / active_days, 2) if active_days else 0.0

    most_active_entry = max(
        daily_summaries,
        key=lambda item: (item["total_minutes"], item["session_count"]),
    )
    most_active_day = {
        "date": most_active_entry["date"],
        "total_minutes": most_active_entry["total_minutes"],
        "session_count": most_active_entry["session_count"],
    }

    start_day = sorted_days[0]
    end_day = sorted_days[-1]
    calendar_days = (end_day - start_day).days + 1
    missing_days_count = calendar_days - active_days
    missing_dates: list[str] = []
    missing_dates_truncated = False
    if missing_days_count > 0:
        if calendar_days <= _MAX_ENUMERATED_GAP_DAYS:
            active_set = set(sorted_days)
            missing_dates = [
                (start_day + timedelta(days=offset)).isoformat()
                for offset in range(calendar_days)
                if (start_day + timedelta(days=offset)) not in active_set
            ]
        else:
            missing_dates_truncated = True

    trend_direction = _compute_duration_trend(
        [entry["total_minutes"] for entry in daily_summaries]
    )

    return {
        "record_count": len(records),
        "total_minutes": total_minutes,
        "total_hours": round(total_minutes / 60.0, 2),
        "active_days": active_days,
        "calendar_days": calendar_days,
        "missing_days_count": missing_days_count,
        "missing_dates": missing_dates,
        "missing_dates_truncated": missing_dates_truncated,
        "date_range": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "average_daily_minutes": average_daily_minutes,
        "most_active_day": most_active_day,
        "trend_direction": trend_direction,
        "minutes_by_activity_type": {
            activity: round(val, 2) for activity, val in sorted(minutes_by_type.items())
        },
        "minutes_by_date_and_type": minutes_by_date_and_type,
        "daily_summaries": daily_summaries,
    }


def _compute_duration_trend(daily_totals: Sequence[float]) -> str:
    """Compare first-half vs second-half mean daily minutes to describe duration direction."""
    if len(daily_totals) < 2:
        return "insufficient_data"

    midpoint = len(daily_totals) // 2
    first_half = daily_totals[:midpoint]
    second_half = daily_totals[midpoint:]
    first_avg = sum(first_half) / len(first_half)
    second_avg = sum(second_half) / len(second_half)

    if first_avg == 0:
        return "increasing" if second_avg > 0 else "stable"

    relative_change = (second_avg - first_avg) / first_avg
    if relative_change >= 0.10:
        return "increasing"
    if relative_change <= -0.10:
        return "decreasing"
    return "stable"


class ProductivityAnalyzer(BaseAnalyzer):
    """Rule-based analyzer for daily developer activity duration and multi-developer trends.

    Aggregates recorded activity durations transparently over time without
    claiming scientifically validated productivity measurements.
    """

    name = "productivity_trends"

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Aggregate activity duration by date, activity type, and developer."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "input_record_count": len(records),
                    "total_valid_sessions": 0,
                    "skipped_invalid_records": len(invalid_reasons),
                    "total_minutes": 0.0,
                    "total_hours": 0.0,
                    "developer_count": 0,
                    "developer_ids": [],
                    "active_days": 0,
                    "calendar_days": 0,
                    "missing_days_count": 0,
                    "missing_dates": [],
                    "missing_dates_truncated": False,
                    "date_range": None,
                    "average_daily_minutes": 0.0,
                    "most_active_day": None,
                    "trend_direction": "insufficient_data",
                    "minutes_by_activity_type": {},
                    "minutes_by_date_and_type": {},
                    "daily_summaries": [],
                    "developer_summaries": {},
                    "invalid_record_reasons": invalid_reasons,
                },
                notes="No valid activity records available for productivity trend analysis.",
            )

        overall = _summarize_developer_records(valid_records)

        records_by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in valid_records:
            dev_id = (record.developer_id or "").strip() or "unknown"
            records_by_developer[dev_id].append(record)

        developer_ids = sorted(records_by_developer.keys())
        developer_summaries = {
            dev_id: _summarize_developer_records(records_by_developer[dev_id])
            for dev_id in developer_ids
        }

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "total_valid_sessions": len(valid_records),
                "skipped_invalid_records": len(invalid_reasons),
                "developer_count": len(developer_ids),
                "developer_ids": developer_ids,
                **overall,
                "developer_summaries": developer_summaries,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=(
                "Descriptive rule-based duration aggregations by date, activity type, and "
                "developer; reflects recorded activity time rather than validated output quality."
            ),
        )
