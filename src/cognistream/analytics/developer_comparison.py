"""Rule-based cross-developer activity comparison analytics module."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.cognitive_load import CognitiveLoadAnalyzer
from cognistream.analytics.flow_state import FlowStateAnalyzer
from cognistream.analytics.productivity import ProductivityAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records

COMPARISON_DISCLAIMER = (
    "Developer comparisons describe recorded activity patterns (such as logged durations, "
    "session continuity, and context-switch rates normalized per active day). They do not "
    "measure employee quality, skill, or actual human productivity."
)


class DeveloperComparisonAnalyzer(BaseAnalyzer):
    """Compares recorded activity patterns across developers using per-active-day normalization.

    Reuses FlowStateAnalyzer, CognitiveLoadAnalyzer, and ProductivityAnalyzer per developer
    without exposing private session notes.
    """

    name = "developer_comparison"

    def __init__(
        self,
        min_flow_session_minutes: int = 25,
        context_switch_threshold_per_hour: int = 6,
        min_sessions_for_volume_confidence: int = 2,
    ) -> None:
        if min_flow_session_minutes <= 0:
            raise ValueError("min_flow_session_minutes must be positive")
        if context_switch_threshold_per_hour <= 0:
            raise ValueError("context_switch_threshold_per_hour must be positive")
        if min_sessions_for_volume_confidence <= 0:
            raise ValueError("min_sessions_for_volume_confidence must be positive")
        self.min_flow_session_minutes = min_flow_session_minutes
        self.context_switch_threshold_per_hour = context_switch_threshold_per_hour
        self.min_sessions_for_volume_confidence = min_sessions_for_volume_confidence

    def _build_developer_profile(
        self,
        developer_id: str,
        dev_records: Sequence[ActivityRecord],
        flow_analyzer: FlowStateAnalyzer,
        load_analyzer: CognitiveLoadAnalyzer,
        prod_analyzer: ProductivityAnalyzer,
    ) -> dict[str, Any]:
        """Compute isolated metrics and per-active-day rates for a single developer."""
        flow_m = flow_analyzer.analyze(dev_records).metrics
        load_m = load_analyzer.analyze(dev_records).metrics
        prod_m = prod_analyzer.analyze(dev_records).metrics

        session_count = len(dev_records)
        total_duration = float(flow_m["total_duration_minutes"])
        uninterrupted_duration = float(flow_m["uninterrupted_duration_minutes"])
        uninterrupted_sessions = int(flow_m["eligible_uninterrupted_sessions"])
        active_days = max(1, int(prod_m["active_days"]))

        minutes_by_type = dict(prod_m["minutes_by_activity_type"])
        activity_type_share = (
            {
                activity: round(minutes / total_duration, 3)
                for activity, minutes in minutes_by_type.items()
            }
            if total_duration > 0
            else {}
        )

        low_volume = session_count < self.min_sessions_for_volume_confidence or total_duration < 30.0

        return {
            "developer_id": developer_id,
            "session_count": session_count,
            "total_duration_minutes": total_duration,
            "average_session_duration_minutes": float(flow_m["average_session_duration_minutes"]),
            "uninterrupted_duration_minutes": uninterrupted_duration,
            "uninterrupted_sessions": uninterrupted_sessions,
            "uninterrupted_time_ratio": float(flow_m["uninterrupted_time_ratio"]),
            "average_focus_score": float(flow_m["average_focus_score"]),
            "overall_focus_level": str(flow_m["overall_focus_level"]),
            "context_switches_per_hour": float(load_m["context_switches_per_hour"]),
            "interruptions_per_hour": float(load_m["interruptions_per_hour"]),
            "active_days": active_days,
            "observation_span_days": int(prod_m["calendar_days"]),
            "date_range": prod_m["date_range"],
            "minutes_per_active_day": round(total_duration / active_days, 2),
            "sessions_per_active_day": round(session_count / active_days, 2),
            "uninterrupted_minutes_per_active_day": round(uninterrupted_duration / active_days, 2),
            "uninterrupted_sessions_per_active_day": round(uninterrupted_sessions / active_days, 2),
            "minutes_by_activity_type": minutes_by_type,
            "activity_type_share": activity_type_share,
            "low_data_volume": low_volume,
        }

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Compare recorded activity patterns across developers safely and transparently."""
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
                    "developer_count": 0,
                    "developer_ids": [],
                    "comparison_ready": False,
                    "comparison_status": "Insufficient Data",
                    "unequal_observation_periods": False,
                    "low_volume_developers": [],
                    "developer_profiles": [],
                    "developer_comparisons": {},
                    "averages_across_developers": {},
                    "methodology_disclaimer": COMPARISON_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"Insufficient valid records for developer comparison. {COMPARISON_DISCLAIMER}",
            )

        by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in valid_records:
            dev_id = (record.developer_id or "").strip() or "unknown"
            by_developer[dev_id].append(record)

        flow_analyzer = FlowStateAnalyzer(min_flow_session_minutes=self.min_flow_session_minutes)
        load_analyzer = CognitiveLoadAnalyzer(
            context_switch_threshold_per_hour=self.context_switch_threshold_per_hour
        )
        prod_analyzer = ProductivityAnalyzer()

        developer_ids = sorted(by_developer.keys())
        profiles = [
            self._build_developer_profile(
                dev_id,
                by_developer[dev_id],
                flow_analyzer,
                load_analyzer,
                prod_analyzer,
            )
            for dev_id in developer_ids
        ]
        comparisons_by_id = {profile["developer_id"]: profile for profile in profiles}

        active_day_counts = {p["active_days"] for p in profiles}
        date_ranges = {
            (p["date_range"]["start"], p["date_range"]["end"])
            for p in profiles
            if p["date_range"] is not None
        }
        unequal_periods = len(profiles) >= 2 and (len(active_day_counts) > 1 or len(date_ranges) > 1)
        low_volume_devs = [p["developer_id"] for p in profiles if p["low_data_volume"]]

        comparison_ready = len(profiles) >= 2
        comparison_status = "Comparable" if comparison_ready else "Single Developer Only"

        n = len(profiles)
        averages = {
            "minutes_per_active_day": round(
                sum(p["minutes_per_active_day"] for p in profiles) / n, 2
            ),
            "sessions_per_active_day": round(
                sum(p["sessions_per_active_day"] for p in profiles) / n, 2
            ),
            "uninterrupted_minutes_per_active_day": round(
                sum(p["uninterrupted_minutes_per_active_day"] for p in profiles) / n, 2
            ),
            "average_session_duration_minutes": round(
                sum(p["average_session_duration_minutes"] for p in profiles) / n, 2
            ),
            "average_focus_score": round(
                sum(p["average_focus_score"] for p in profiles) / n, 2
            ),
            "context_switches_per_hour": round(
                sum(p["context_switches_per_hour"] for p in profiles) / n, 2
            ),
        }

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "total_valid_sessions": len(valid_records),
                "skipped_invalid_records": len(invalid_reasons),
                "developer_count": len(profiles),
                "developer_ids": developer_ids,
                "comparison_ready": comparison_ready,
                "comparison_status": comparison_status,
                "unequal_observation_periods": unequal_periods,
                "low_volume_developers": low_volume_devs,
                "developer_profiles": profiles,
                "developer_comparisons": comparisons_by_id,
                "averages_across_developers": averages,
                "methodology_disclaimer": COMPARISON_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=COMPARISON_DISCLAIMER,
        )
