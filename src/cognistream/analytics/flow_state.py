"""Rule-based flow-state analytics module."""

from __future__ import annotations

from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records

FOCUS_LEVELS = ("Deep Flow", "Moderate Focus", "Light Focus", "Fragmented")


def _categorize_focus_score(score: float) -> str:
    """Map a numeric focus score (0-100) to an interpretable focus category."""
    if score >= 75.0:
        return "Deep Flow"
    if score >= 50.0:
        return "Moderate Focus"
    if score >= 25.0:
        return "Light Focus"
    return "Fragmented"


class FlowStateAnalyzer(BaseAnalyzer):
    """Rule-based analyzer for identifying uninterrupted work sessions and focus levels.

    Uses transparent heuristic rules over ActivityRecord fields rather than
    scientifically validated cognitive measurements.
    """

    name = "flow_state"

    def __init__(
        self,
        min_flow_session_minutes: int = 25,
        target_flow_session_minutes: int = 60,
    ) -> None:
        if min_flow_session_minutes <= 0:
            raise ValueError("min_flow_session_minutes must be positive")
        if target_flow_session_minutes <= 0:
            raise ValueError("target_flow_session_minutes must be positive")
        self.min_flow_session_minutes = min_flow_session_minutes
        self.target_flow_session_minutes = target_flow_session_minutes

    def _score_session(self, record: ActivityRecord) -> dict[str, Any]:
        """Score a single valid session using transparent duration and continuity rules."""
        duration = round(float(record.duration_minutes), 2)
        is_uninterrupted = (
            record.interruption_count == 0 and duration >= self.min_flow_session_minutes
        )

        # Up to 50 pts for session duration relative to target_flow_session_minutes.
        duration_points = min(50.0, (duration / self.target_flow_session_minutes) * 50.0)

        # Up to 50 pts for continuity, penalized by interruptions and context switches.
        raw_continuity = max(
            0.0,
            50.0 - (record.interruption_count * 12.0) - (record.context_switches * 4.0),
        )
        # Scale continuity when the interval falls below the minimum flow duration threshold.
        if duration < self.min_flow_session_minutes:
            continuity_points = raw_continuity * (duration / self.min_flow_session_minutes)
        else:
            continuity_points = raw_continuity

        focus_score = round(min(100.0, duration_points + continuity_points), 2)
        focus_level = _categorize_focus_score(focus_score)

        threshold_status = (
            f"met the {self.min_flow_session_minutes} min threshold"
            if duration >= self.min_flow_session_minutes
            else f"fell below the {self.min_flow_session_minutes} min threshold"
        )
        explanation = (
            f"{duration:.1f} min {record.activity_type} session {threshold_status} with "
            f"{record.interruption_count} interruption(s) and {record.context_switches} "
            f"context switch(es) -> score {focus_score:.1f}/100 ({focus_level})."
        )

        return {
            "session_id": record.session_id,
            "timestamp": record.timestamp.isoformat(),
            "activity_type": record.activity_type,
            "duration_minutes": duration,
            "interruption_count": record.interruption_count,
            "context_switches": record.context_switches,
            "is_uninterrupted": is_uninterrupted,
            "focus_score": focus_score,
            "focus_level": focus_level,
            "explanation": explanation,
        }

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Analyze activity records for uninterrupted sessions, focus scores, and focus levels."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "min_flow_session_minutes": self.min_flow_session_minutes,
                    "target_flow_session_minutes": self.target_flow_session_minutes,
                    "input_record_count": len(records),
                    "total_valid_sessions": 0,
                    "skipped_invalid_records": len(invalid_reasons),
                    "eligible_uninterrupted_sessions": 0,
                    "uninterrupted_session_ids": [],
                    "total_duration_minutes": 0.0,
                    "uninterrupted_duration_minutes": 0.0,
                    "uninterrupted_time_ratio": 0.0,
                    "average_session_duration_minutes": 0.0,
                    "longest_uninterrupted_minutes": 0.0,
                    "total_interruptions": 0,
                    "total_context_switches": 0,
                    "interruptions_per_hour": 0.0,
                    "context_switches_per_hour": 0.0,
                    "average_focus_score": 0.0,
                    "overall_focus_level": "Insufficient Data",
                    "focus_level_distribution": {level: 0 for level in FOCUS_LEVELS},
                    "session_breakdown": [],
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=(
                    "No valid activity records available for rule-based flow-state analysis."
                ),
            )

        session_breakdown = [self._score_session(record) for record in valid_records]
        uninterrupted_sessions = [s for s in session_breakdown if s["is_uninterrupted"]]

        total_duration = round(sum(s["duration_minutes"] for s in session_breakdown), 2)
        uninterrupted_duration = round(
            sum(s["duration_minutes"] for s in uninterrupted_sessions), 2
        )
        total_interruptions = sum(s["interruption_count"] for s in session_breakdown)
        total_switches = sum(s["context_switches"] for s in session_breakdown)
        total_hours = total_duration / 60.0

        avg_focus_score = round(
            sum(s["focus_score"] for s in session_breakdown) / len(session_breakdown), 2
        )
        overall_level = _categorize_focus_score(avg_focus_score)

        distribution = {level: 0 for level in FOCUS_LEVELS}
        for item in session_breakdown:
            distribution[item["focus_level"]] += 1

        longest_uninterrupted = (
            max(s["duration_minutes"] for s in uninterrupted_sessions)
            if uninterrupted_sessions
            else 0.0
        )

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "min_flow_session_minutes": self.min_flow_session_minutes,
                "target_flow_session_minutes": self.target_flow_session_minutes,
                "input_record_count": len(records),
                "total_valid_sessions": len(valid_records),
                "skipped_invalid_records": len(invalid_reasons),
                "eligible_uninterrupted_sessions": len(uninterrupted_sessions),
                "uninterrupted_session_ids": [s["session_id"] for s in uninterrupted_sessions],
                "total_duration_minutes": total_duration,
                "uninterrupted_duration_minutes": uninterrupted_duration,
                "uninterrupted_time_ratio": round(uninterrupted_duration / total_duration, 2),
                "average_session_duration_minutes": round(
                    total_duration / len(valid_records), 2
                ),
                "longest_uninterrupted_minutes": round(longest_uninterrupted, 2),
                "total_interruptions": total_interruptions,
                "total_context_switches": total_switches,
                "interruptions_per_hour": round(total_interruptions / total_hours, 2),
                "context_switches_per_hour": round(total_switches / total_hours, 2),
                "average_focus_score": avg_focus_score,
                "overall_focus_level": overall_level,
                "focus_level_distribution": distribution,
                "session_breakdown": session_breakdown,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=(
                "Rule-based heuristic estimate derived from session duration, interruptions, "
                "and context switches; not a scientifically validated cognitive measurement."
            ),
        )
