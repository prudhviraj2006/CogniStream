"""Rule-based workload distribution analytics module."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
import math
import statistics
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import sortable_timestamp

WORKLOAD_DISCLAIMER = (
    "Workload distribution metrics summarize logged activity durations, session-length "
    "categories, statistical day-to-day dispersion, and activity-type concentration. "
    "They are descriptive statistical indicators only and do not diagnose burnout, "
    "medical conditions, or scientifically validated productivity."
)


def _is_valid_duration(value: Any) -> bool:
    """Return True if value is a finite non-negative number (excluding booleans)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def _categorize_concentration(hhi: float) -> str:
    """Map Herfindahl-Hirschman concentration index (0-1) to an interpretable label."""
    if hhi >= 0.65:
        return "High Concentration"
    if hhi >= 0.40:
        return "Moderate Concentration"
    return "Balanced"


class WorkloadDistributionAnalyzer(BaseAnalyzer):
    """Analyzes activity-type concentration, session-length buckets, and daily/weekly workload.

    Uses transparent configurable thresholds and descriptive population statistics
    (mean + std_multiplier * std) over UTC-normalized activity records.
    """

    name = "workload_distribution"

    def __init__(
        self,
        short_session_max_minutes: float = 20.0,
        long_session_min_minutes: float = 60.0,
        extended_session_min_minutes: float = 120.0,
        high_day_std_multiplier: float = 1.5,
        min_days_for_statistical_baseline: int = 3,
    ) -> None:
        if short_session_max_minutes <= 0:
            raise ValueError("short_session_max_minutes must be positive")
        if long_session_min_minutes <= short_session_max_minutes:
            raise ValueError("long_session_min_minutes must exceed short_session_max_minutes")
        if extended_session_min_minutes <= long_session_min_minutes:
            raise ValueError("extended_session_min_minutes must exceed long_session_min_minutes")
        if high_day_std_multiplier <= 0:
            raise ValueError("high_day_std_multiplier must be positive")
        if min_days_for_statistical_baseline < 2:
            raise ValueError("min_days_for_statistical_baseline must be at least 2")

        self.short_session_max_minutes = float(short_session_max_minutes)
        self.long_session_min_minutes = float(long_session_min_minutes)
        self.extended_session_min_minutes = float(extended_session_min_minutes)
        self.high_day_std_multiplier = float(high_day_std_multiplier)
        self.min_days_for_statistical_baseline = min_days_for_statistical_baseline

    def _classify_session_length(self, duration_minutes: float) -> str:
        """Classify a positive-duration session into a configurable length category."""
        if duration_minutes < self.short_session_max_minutes:
            return "Short"
        if duration_minutes < self.long_session_min_minutes:
            return "Medium"
        if duration_minutes < self.extended_session_min_minutes:
            return "Long"
        return "Extended"

    def _summarize_workload(self, records: Sequence[ActivityRecord]) -> dict[str, Any]:
        """Compute activity distribution, session buckets, concentration, and daily/weekly views."""
        zero_duration_count = 0
        positive_records: list[ActivityRecord] = []
        for record in records:
            if float(record.duration_minutes) == 0.0:
                zero_duration_count += 1
            else:
                positive_records.append(record)

        type_stats: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "minutes": 0.0}
        )
        length_order = ("Short", "Medium", "Long", "Extended")
        length_stats: dict[str, dict[str, Any]] = {
            name: {"count": 0, "minutes": 0.0} for name in length_order
        }
        daily_buckets: dict[date, dict[str, Any]] = {}
        weekly_buckets: dict[str, dict[str, Any]] = {}

        for record in positive_records:
            utc_ts = sortable_timestamp(record.timestamp)
            day_val = utc_ts.date()
            iso_year, iso_week, _ = utc_ts.isocalendar()
            week_key = f"{iso_year}-W{iso_week:02d}"
            duration = float(record.duration_minutes)

            type_stats[record.activity_type]["count"] += 1
            type_stats[record.activity_type]["minutes"] += duration

            bucket_name = self._classify_session_length(duration)
            length_stats[bucket_name]["count"] += 1
            length_stats[bucket_name]["minutes"] += duration

            day_entry = daily_buckets.setdefault(
                day_val,
                {
                    "date": day_val.isoformat(),
                    "weekday": utc_ts.strftime("%A"),
                    "session_count": 0,
                    "total_minutes": 0.0,
                    "types": set(),
                },
            )
            day_entry["session_count"] += 1
            day_entry["total_minutes"] += duration
            day_entry["types"].add(record.activity_type)

            week_entry = weekly_buckets.setdefault(
                week_key,
                {
                    "week": week_key,
                    "dates": set(),
                    "session_count": 0,
                    "total_minutes": 0.0,
                    "minutes_by_type": defaultdict(float),
                },
            )
            week_entry["dates"].add(day_val)
            week_entry["session_count"] += 1
            week_entry["total_minutes"] += duration
            week_entry["minutes_by_type"][record.activity_type] += duration

        total_minutes = round(sum(float(r.duration_minutes) for r in positive_records), 2)
        positive_count = len(positive_records)

        activity_distribution: list[dict[str, Any]] = []
        share_by_type: dict[str, float] = {}
        minutes_by_type: dict[str, float] = {}
        for act_type in sorted(type_stats.keys()):
            entry = type_stats[act_type]
            mins = round(entry["minutes"], 2)
            cnt = entry["count"]
            share = round(mins / total_minutes, 3) if total_minutes > 0 else 0.0
            minutes_by_type[act_type] = mins
            share_by_type[act_type] = share
            activity_distribution.append(
                {
                    "activity_type": act_type,
                    "session_count": cnt,
                    "total_minutes": mins,
                    "share_of_total_minutes": share,
                    "average_session_minutes": round(mins / cnt, 2) if cnt > 0 else 0.0,
                }
            )

        if total_minutes > 0 and share_by_type:
            raw_shares = [
                type_stats[act]["minutes"] / total_minutes for act in type_stats
            ]
            hhi = round(sum(s * s for s in raw_shares), 3)
            diversity_index = round(max(0.0, 1.0 - hhi), 3)
            concentration_level = _categorize_concentration(hhi)
            dominant_type = max(
                sorted(type_stats.keys()),
                key=lambda act: type_stats[act]["minutes"],
            )
            dominant_share = share_by_type[dominant_type]
        else:
            hhi = 0.0
            diversity_index = 0.0
            concentration_level = "Insufficient Data"
            dominant_type = None
            dominant_share = 0.0

        session_length_distribution = []
        for cat in length_order:
            cnt = length_stats[cat]["count"]
            mins = round(length_stats[cat]["minutes"], 2)
            session_length_distribution.append(
                {
                    "category": cat,
                    "session_count": cnt,
                    "total_minutes": mins,
                    "share_of_sessions": round(cnt / positive_count, 3) if positive_count else 0.0,
                    "share_of_minutes": round(mins / total_minutes, 3) if total_minutes else 0.0,
                }
            )

        daily_workload = []
        for day_key in sorted(daily_buckets.keys()):
            d = daily_buckets[day_key]
            daily_workload.append(
                {
                    "date": d["date"],
                    "weekday": d["weekday"],
                    "session_count": d["session_count"],
                    "total_minutes": round(d["total_minutes"], 2),
                    "active_activity_types": sorted(d["types"]),
                }
            )

        weekly_workload = []
        for week_key in sorted(weekly_buckets.keys()):
            w = weekly_buckets[week_key]
            active_days_in_week = len(w["dates"])
            w_mins = round(w["total_minutes"], 2)
            dom_week_act = (
                max(
                    sorted(w["minutes_by_type"].keys()),
                    key=lambda a: w["minutes_by_type"][a],
                )
                if w["minutes_by_type"]
                else None
            )
            weekly_workload.append(
                {
                    "week": week_key,
                    "week_start_date": min(w["dates"]).isoformat(),
                    "active_days": active_days_in_week,
                    "session_count": w["session_count"],
                    "total_minutes": w_mins,
                    "average_daily_minutes": (
                        round(w_mins / active_days_in_week, 2) if active_days_in_week else 0.0
                    ),
                    "dominant_activity_type": dom_week_act,
                }
            )

        daily_totals = [d["total_minutes"] for d in daily_workload]
        baseline_available = len(daily_totals) >= self.min_days_for_statistical_baseline
        high_workload_days: list[dict[str, Any]] = []
        if daily_totals:
            daily_mean = round(statistics.mean(daily_totals), 2)
            daily_std = round(statistics.pstdev(daily_totals), 2) if len(daily_totals) > 1 else 0.0
            high_threshold = round(daily_mean + (self.high_day_std_multiplier * daily_std), 2)
            if baseline_available and daily_std > 0:
                for day_item in daily_workload:
                    if day_item["total_minutes"] > high_threshold:
                        z_score = round((day_item["total_minutes"] - daily_mean) / daily_std, 2)
                        high_workload_days.append(
                            {
                                "date": day_item["date"],
                                "total_minutes": day_item["total_minutes"],
                                "session_count": day_item["session_count"],
                                "deviation_above_mean_minutes": round(
                                    day_item["total_minutes"] - daily_mean, 2
                                ),
                                "z_score": z_score,
                            }
                        )
        else:
            daily_mean = 0.0
            daily_std = 0.0
            high_threshold = 0.0

        explanations = {
            "concentration": (
                f"Herfindahl concentration index is {hhi:.3f} ({concentration_level}); "
                f"dominant activity '{dominant_type}' accounts for {dominant_share * 100:.1f}% "
                "of positive-duration minutes."
                if dominant_type is not None
                else "No positive-duration sessions available to compute activity concentration."
            ),
            "session_lengths": (
                f"Classified {positive_count} positive-duration session(s) using thresholds "
                f"Short < {self.short_session_max_minutes:.0f}m, "
                f"Medium {self.short_session_max_minutes:.0f}–<{self.long_session_min_minutes:.0f}m, "
                f"Long {self.long_session_min_minutes:.0f}–<{self.extended_session_min_minutes:.0f}m, "
                f"Extended >= {self.extended_session_min_minutes:.0f}m"
                + (
                    f" ({zero_duration_count} zero-duration session(s) excluded from duration buckets)."
                    if zero_duration_count
                    else "."
                )
            ),
            "high_workload_days": (
                f"Statistical baseline (mean {daily_mean:.1f}m + "
                f"{self.high_day_std_multiplier:.1f} * std {daily_std:.1f}m = "
                f"{high_threshold:.1f}m) flagged {len(high_workload_days)} day(s)."
                if baseline_available
                else f"Need at least {self.min_days_for_statistical_baseline} active days "
                f"(observed {len(daily_totals)}) for statistical high-duration day detection."
            ),
            "weekly_distribution": (
                f"Summarized {len(weekly_workload)} ISO week(s) across {len(daily_workload)} "
                "active UTC day(s)."
            ),
        }

        return {
            "total_records_analyzed": len(records),
            "positive_duration_sessions": positive_count,
            "zero_duration_sessions_count": zero_duration_count,
            "total_minutes": total_minutes,
            "active_days": len(daily_workload),
            "week_count": len(weekly_workload),
            "minutes_by_activity_type": minutes_by_type,
            "share_by_activity_type": share_by_type,
            "activity_type_distribution": activity_distribution,
            "concentration_index": hhi,
            "diversity_index": diversity_index,
            "concentration_level": concentration_level,
            "dominant_activity_type": dominant_type,
            "dominant_activity_share": dominant_share,
            "session_length_thresholds": {
                "short_max_exclusive": self.short_session_max_minutes,
                "long_min_inclusive": self.long_session_min_minutes,
                "extended_min_inclusive": self.extended_session_min_minutes,
            },
            "session_length_distribution": session_length_distribution,
            "daily_mean_minutes": daily_mean,
            "daily_std_minutes": daily_std,
            "high_day_threshold_minutes": high_threshold,
            "statistical_baseline_available": baseline_available,
            "high_workload_days": high_workload_days,
            "daily_workload": daily_workload,
            "weekly_workload": weekly_workload,
            "explanations": explanations,
        }

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Analyze activity-type concentration, session-length buckets, and daily/weekly load."""
        valid_records: list[ActivityRecord] = []
        invalid_reasons: list[str] = []

        for idx, record in enumerate(records):
            if not isinstance(record, ActivityRecord):
                invalid_reasons.append(f"Record #{idx}: not an ActivityRecord instance.")
                continue
            if not (record.session_id or "").strip() or not (record.activity_type or "").strip():
                invalid_reasons.append(f"Record #{idx}: missing session_id or activity_type.")
                continue
            if not isinstance(record.timestamp, datetime):
                invalid_reasons.append(f"Record #{idx}: missing or invalid timestamp.")
                continue
            if not _is_valid_duration(record.duration_minutes):
                invalid_reasons.append(f"Record #{idx}: invalid or negative duration_minutes.")
                continue
            valid_records.append(record)

        valid_records.sort(key=lambda item: sortable_timestamp(item.timestamp))

        if not valid_records:
            empty_summary = self._summarize_workload([])
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "input_record_count": len(records),
                    "skipped_invalid_records": len(invalid_reasons),
                    "developer_count": 0,
                    "developer_ids": [],
                    **empty_summary,
                    "developer_workloads": {},
                    "methodology_disclaimer": WORKLOAD_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Insufficient valid records for workload distribution analysis. {WORKLOAD_DISCLAIMER}",
            )

        overall = self._summarize_workload(valid_records)
        by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in valid_records:
            dev_id = (record.developer_id or "").strip() or "unknown"
            by_developer[dev_id].append(record)

        developer_ids = sorted(by_developer.keys())
        developer_workloads = {
            dev_id: self._summarize_workload(by_developer[dev_id])
            for dev_id in developer_ids
        }

        status = (
            "rule_based"
            if overall["positive_duration_sessions"] > 0
            else "insufficient_data"
        )

        return AnalyticsResult(
            analyzer=self.name,
            status=status,
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "skipped_invalid_records": len(invalid_reasons),
                "developer_count": len(developer_ids),
                "developer_ids": developer_ids,
                **overall,
                "developer_workloads": developer_workloads,
                "methodology_disclaimer": WORKLOAD_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=WORKLOAD_DISCLAIMER,
        )
