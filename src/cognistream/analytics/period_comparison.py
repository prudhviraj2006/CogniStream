"""Rule-based period-over-period productivity comparison analytics module."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.cognitive_load import CognitiveLoadAnalyzer
from cognistream.analytics.flow_state import FlowStateAnalyzer
from cognistream.analytics.productivity import ProductivityAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records, sortable_timestamp

PERIOD_COMPARISON_DISCLAIMER = (
    "Period-over-period comparisons measure changes in logged activity durations, "
    "session continuity, and switching rates between two date ranges. They describe "
    "recorded work patterns only and do not evaluate employee performance or actual output quality."
)

COMPARED_METRICS = (
    "total_duration_minutes",
    "session_count",
    "active_days",
    "average_daily_minutes",
    "average_session_duration_minutes",
    "uninterrupted_sessions",
    "uninterrupted_duration_minutes",
    "uninterrupted_time_ratio",
    "average_focus_score",
    "context_switches_per_hour",
    "interruptions_per_hour",
)


def _empty_period_summary(start: date | None, end: date | None) -> dict[str, Any]:
    """Return a zeroed summary dictionary for an empty date period."""
    return {
        "date_range": (
            {"start": start.isoformat(), "end": end.isoformat()}
            if start is not None and end is not None
            else None
        ),
        "session_count": 0,
        "active_days": 0,
        "calendar_days": (end - start).days + 1 if start is not None and end is not None else 0,
        "missing_days_count": (end - start).days + 1 if start is not None and end is not None else 0,
        "total_duration_minutes": 0.0,
        "average_daily_minutes": 0.0,
        "average_session_duration_minutes": 0.0,
        "uninterrupted_sessions": 0,
        "uninterrupted_duration_minutes": 0.0,
        "uninterrupted_time_ratio": 0.0,
        "average_focus_score": 0.0,
        "context_switches_per_hour": 0.0,
        "interruptions_per_hour": 0.0,
    }


def _compute_delta(val_a: float, val_b: float) -> dict[str, Any]:
    """Compute absolute difference, safe percentage change, and direction from Period A to B."""
    abs_change = round(val_b - val_a, 2)
    if val_a == 0 and val_b == 0:
        pct_change: float | None = 0.0
        pct_note = None
    elif val_a == 0:
        pct_change = None
        pct_note = "Period A baseline is 0; percentage change is undefined."
    else:
        pct_change = round(((val_b - val_a) / abs(val_a)) * 100.0, 2)
        pct_note = None

    if abs_change > 0:
        direction = "increased"
    elif abs_change < 0:
        direction = "decreased"
    else:
        direction = "unchanged"

    result: dict[str, Any] = {
        "period_a": round(val_a, 2),
        "period_b": round(val_b, 2),
        "absolute_change": abs_change,
        "percentage_change": pct_change,
        "direction": direction,
    }
    if pct_note is not None:
        result["percentage_note"] = pct_note
    return result


def _format_pct_phrase(delta: dict[str, Any]) -> str:
    """Format percentage change cleanly for human-readable explanations."""
    pct = delta["percentage_change"]
    if pct is None:
        return "from a zero baseline"
    sign = "+" if pct > 0 else ""
    return f"({sign}{pct:.1f}%)"


class PeriodComparisonAnalyzer(BaseAnalyzer):
    """Compares productivity, duration, and focus-related metrics across two date ranges."""

    name = "period_comparison"

    def __init__(
        self,
        period_a_start: date | None = None,
        period_a_end: date | None = None,
        period_b_start: date | None = None,
        period_b_end: date | None = None,
        min_flow_session_minutes: int = 25,
        context_switch_threshold_per_hour: int = 6,
    ) -> None:
        if min_flow_session_minutes <= 0:
            raise ValueError("min_flow_session_minutes must be positive")
        if context_switch_threshold_per_hour <= 0:
            raise ValueError("context_switch_threshold_per_hour must be positive")
        if (period_a_start is None) != (period_a_end is None):
            raise ValueError("Both period_a_start and period_a_end must be provided together")
        if (period_b_start is None) != (period_b_end is None):
            raise ValueError("Both period_b_start and period_b_end must be provided together")
        if period_a_start is not None and period_a_end is not None and period_a_start > period_a_end:
            raise ValueError("period_a_start cannot be after period_a_end")
        if period_b_start is not None and period_b_end is not None and period_b_start > period_b_end:
            raise ValueError("period_b_start cannot be after period_b_end")

        self.period_a_start = period_a_start
        self.period_a_end = period_a_end
        self.period_b_start = period_b_start
        self.period_b_end = period_b_end
        self.min_flow_session_minutes = min_flow_session_minutes
        self.context_switch_threshold_per_hour = context_switch_threshold_per_hour

    def _resolve_date_ranges(
        self,
        valid_records: Sequence[ActivityRecord],
        period_a: tuple[date, date] | None = None,
        period_b: tuple[date, date] | None = None,
    ) -> tuple[tuple[date, date] | None, tuple[date, date] | None, str]:
        """Resolve explicit or auto-split Period A and Period B UTC date windows."""
        range_a = period_a or (
            (self.period_a_start, self.period_a_end)
            if self.period_a_start is not None and self.period_a_end is not None
            else None
        )
        range_b = period_b or (
            (self.period_b_start, self.period_b_end)
            if self.period_b_start is not None and self.period_b_end is not None
            else None
        )

        for label, r in (("period_a", range_a), ("period_b", range_b)):
            if r is not None and r[0] > r[1]:
                raise ValueError(f"{label} start date cannot be after end date")

        if range_a is not None and range_b is not None:
            return range_a, range_b, "explicit"

        unique_dates = sorted({sortable_timestamp(r.timestamp).date() for r in valid_records})
        if len(unique_dates) < 2:
            return range_a, range_b, "insufficient_dates"

        midpoint = len(unique_dates) // 2
        auto_a = (unique_dates[0], unique_dates[midpoint - 1])
        auto_b = (unique_dates[midpoint], unique_dates[-1])
        return range_a or auto_a, range_b or auto_b, "auto_midpoint_split"

    def _summarize_period(
        self,
        records: Sequence[ActivityRecord],
        start: date | None,
        end: date | None,
    ) -> dict[str, Any]:
        """Compute period metrics by reusing FlowState, CognitiveLoad, and Productivity analyzers."""
        if not records:
            return _empty_period_summary(start, end)

        flow_m = FlowStateAnalyzer(
            min_flow_session_minutes=self.min_flow_session_minutes
        ).analyze(records).metrics
        load_m = CognitiveLoadAnalyzer(
            context_switch_threshold_per_hour=self.context_switch_threshold_per_hour
        ).analyze(records).metrics
        prod_m = ProductivityAnalyzer().analyze(records).metrics

        calendar_days = (end - start).days + 1 if start is not None and end is not None else int(prod_m["calendar_days"])
        active_days = int(prod_m["active_days"])
        missing_days = max(0, calendar_days - active_days)

        return {
            "date_range": (
                {"start": start.isoformat(), "end": end.isoformat()}
                if start is not None and end is not None
                else prod_m["date_range"]
            ),
            "session_count": len(records),
            "active_days": active_days,
            "calendar_days": calendar_days,
            "missing_days_count": missing_days,
            "total_duration_minutes": float(prod_m["total_minutes"]),
            "average_daily_minutes": float(prod_m["average_daily_minutes"]),
            "average_session_duration_minutes": float(flow_m["average_session_duration_minutes"]),
            "uninterrupted_sessions": int(flow_m["eligible_uninterrupted_sessions"]),
            "uninterrupted_duration_minutes": float(flow_m["uninterrupted_duration_minutes"]),
            "uninterrupted_time_ratio": float(flow_m["uninterrupted_time_ratio"]),
            "average_focus_score": float(flow_m["average_focus_score"]),
            "context_switches_per_hour": float(load_m["context_switches_per_hour"]),
            "interruptions_per_hour": float(load_m["interruptions_per_hour"]),
        }

    def _compare_pair(
        self,
        records_a: Sequence[ActivityRecord],
        records_b: Sequence[ActivityRecord],
        range_a: tuple[date, date],
        range_b: tuple[date, date],
    ) -> dict[str, Any]:
        """Compare Period A and Period B summaries and build human-readable explanations."""
        summary_a = self._summarize_period(records_a, range_a[0], range_a[1])
        summary_b = self._summarize_period(records_b, range_b[0], range_b[1])

        comparisons = {
            metric: _compute_delta(float(summary_a[metric]), float(summary_b[metric]))
            for metric in COMPARED_METRICS
        }

        both_have_data = bool(records_a) and bool(records_b)
        tot = comparisons["total_duration_minutes"]
        dur = comparisons["average_session_duration_minutes"]
        unint = comparisons["uninterrupted_duration_minutes"]
        focus = comparisons["average_focus_score"]
        switches = comparisons["context_switches_per_hour"]

        if not both_have_data:
            missing_side = (
                "both Period A and Period B"
                if not records_a and not records_b
                else ("Period A" if not records_a else "Period B")
            )
            explanations = {
                "summary": f"Full comparison unavailable: no valid activity records in {missing_side}.",
                "total_activity": (
                    f"Total duration moved from {tot['period_a']:.1f} min to {tot['period_b']:.1f} min."
                ),
                "session_duration": "Average session duration comparison requires sessions in both periods.",
                "focus": "Focus comparison requires sessions in both periods.",
            }
        else:
            explanations = {
                "summary": (
                    f"Comparing Period B ({range_b[0].isoformat()} to {range_b[1].isoformat()}) "
                    f"against Period A ({range_a[0].isoformat()} to {range_a[1].isoformat()}): "
                    f"total recorded activity {tot['direction']} by {abs(tot['absolute_change']):.1f} min "
                    f"{_format_pct_phrase(tot)}."
                ),
                "total_activity": (
                    f"Total duration {tot['direction']} from {tot['period_a']:.1f} min to "
                    f"{tot['period_b']:.1f} min ({tot['absolute_change']:+.1f} min "
                    f"{_format_pct_phrase(tot)})."
                ),
                "session_duration": (
                    f"Average session duration {dur['direction']} from {dur['period_a']:.1f} min "
                    f"to {dur['period_b']:.1f} min ({dur['absolute_change']:+.1f} min "
                    f"{_format_pct_phrase(dur)})."
                ),
                "focus": (
                    f"Uninterrupted duration {unint['direction']} from {unint['period_a']:.1f} min "
                    f"to {unint['period_b']:.1f} min ({unint['absolute_change']:+.1f} min "
                    f"{_format_pct_phrase(unint)}); average focus score {focus['direction']} by "
                    f"{focus['absolute_change']:+.1f} pts and context switches/hr {switches['direction']} "
                    f"by {switches['absolute_change']:+.2f}/hr."
                ),
            }

        return {
            "comparison_ready": both_have_data,
            "period_a": summary_a,
            "period_b": summary_b,
            "comparisons": comparisons,
            "explanations": explanations,
        }

    def analyze(
        self,
        records: Sequence[ActivityRecord],
        period_a: tuple[date, date] | None = None,
        period_b: tuple[date, date] | None = None,
    ) -> AnalyticsResult:
        """Compare productivity, session duration, and focus metrics between two date ranges."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "input_record_count": len(records),
                    "skipped_invalid_records": len(invalid_reasons),
                    "selection_mode": "insufficient_data",
                    "comparison_ready": False,
                    "period_a": _empty_period_summary(self.period_a_start, self.period_a_end),
                    "period_b": _empty_period_summary(self.period_b_start, self.period_b_end),
                    "comparisons": {},
                    "developer_period_comparisons": {},
                    "explanations": {
                        "summary": "Insufficient valid records for period comparison.",
                    },
                    "methodology_disclaimer": PERIOD_COMPARISON_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Insufficient valid records for period comparison. {PERIOD_COMPARISON_DISCLAIMER}",
            )

        range_a, range_b, selection_mode = self._resolve_date_ranges(
            valid_records, period_a=period_a, period_b=period_b
        )
        if range_a is None or range_b is None:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=len(valid_records),
                metrics={
                    "input_record_count": len(records),
                    "skipped_invalid_records": len(invalid_reasons),
                    "selection_mode": selection_mode,
                    "comparison_ready": False,
                    "period_a": _empty_period_summary(None, None),
                    "period_b": _empty_period_summary(None, None),
                    "comparisons": {},
                    "developer_period_comparisons": {},
                    "explanations": {
                        "summary": (
                            "Need at least two distinct UTC dates (or two explicit date ranges) "
                            "to compare periods."
                        ),
                    },
                    "methodology_disclaimer": PERIOD_COMPARISON_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Need two distinct dates or explicit ranges for comparison. {PERIOD_COMPARISON_DISCLAIMER}",
            )

        records_a = [
            r
            for r in valid_records
            if range_a[0] <= sortable_timestamp(r.timestamp).date() <= range_a[1]
        ]
        records_b = [
            r
            for r in valid_records
            if range_b[0] <= sortable_timestamp(r.timestamp).date() <= range_b[1]
        ]

        overall = self._compare_pair(records_a, records_b, range_a, range_b)

        devs_a: dict[str, list[ActivityRecord]] = defaultdict(list)
        devs_b: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in records_a:
            devs_a[(record.developer_id or "").strip() or "unknown"].append(record)
        for record in records_b:
            devs_b[(record.developer_id or "").strip() or "unknown"].append(record)

        all_devs = sorted(set(devs_a.keys()) | set(devs_b.keys()))
        developer_period_comparisons = {
            dev_id: self._compare_pair(devs_a[dev_id], devs_b[dev_id], range_a, range_b)
            for dev_id in all_devs
        }

        status = "rule_based" if overall["comparison_ready"] else "insufficient_data"

        return AnalyticsResult(
            analyzer=self.name,
            status=status,
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "skipped_invalid_records": len(invalid_reasons),
                "selection_mode": selection_mode,
                "developer_count": len(all_devs),
                "developer_ids": all_devs,
                **overall,
                "developer_period_comparisons": developer_period_comparisons,
                "methodology_disclaimer": PERIOD_COMPARISON_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=PERIOD_COMPARISON_DISCLAIMER,
        )
