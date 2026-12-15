"""Rule-based cognitive load estimation module."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records, sortable_timestamp


def _categorize_load_score(score: float) -> str:
    """Map an estimated cognitive load score (0-100) to an interpretable level."""
    if score >= 70.0:
        return "High"
    if score >= 40.0:
        return "Moderate"
    return "Low"


def _categorize_fragmentation(index: float) -> str:
    """Map a fragmentation index (0.0-1.0) to a qualitative level."""
    if index >= 0.65:
        return "High"
    if index >= 0.35:
        return "Moderate"
    return "Low"


class CognitiveLoadAnalyzer(BaseAnalyzer):
    """Rule-based estimator for cognitive load indicators using ActivityRecord metadata.

    Produces estimated heuristic indicators derived from context switches,
    interruptions, and session fragmentation — not direct cognitive measurements.
    """

    name = "cognitive_load"

    def __init__(
        self,
        context_switch_threshold_per_hour: int = 6,
        interruption_threshold_per_hour: float = 3.0,
        short_session_cutoff_minutes: int = 25,
    ) -> None:
        if context_switch_threshold_per_hour <= 0:
            raise ValueError("context_switch_threshold_per_hour must be positive")
        if interruption_threshold_per_hour <= 0:
            raise ValueError("interruption_threshold_per_hour must be positive")
        if short_session_cutoff_minutes <= 0:
            raise ValueError("short_session_cutoff_minutes must be positive")
        self.context_switch_threshold_per_hour = context_switch_threshold_per_hour
        self.interruption_threshold_per_hour = interruption_threshold_per_hour
        self.short_session_cutoff_minutes = short_session_cutoff_minutes

    def _analyze_switching_periods(
        self, records: Sequence[ActivityRecord]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Identify individual sessions and hourly windows with frequent context switching."""
        high_sessions: list[dict[str, Any]] = []
        windows: dict[str, dict[str, Any]] = {}

        for record in records:
            hours = record.duration_minutes / 60.0
            session_rate = round(record.context_switches / hours, 2)
            if (
                record.context_switches > 0
                and session_rate >= self.context_switch_threshold_per_hour
            ):
                high_sessions.append(
                    {
                        "session_id": record.session_id,
                        "timestamp": record.timestamp.isoformat(),
                        "activity_type": record.activity_type,
                        "duration_minutes": round(record.duration_minutes, 2),
                        "context_switches": record.context_switches,
                        "switches_per_hour": session_rate,
                    }
                )

            window_key = sortable_timestamp(record.timestamp).strftime("%Y-%m-%dT%H:00Z")
            bucket = windows.setdefault(
                window_key,
                {
                    "window_start": window_key,
                    "session_count": 0,
                    "total_minutes": 0.0,
                    "context_switches": 0,
                    "session_ids": [],
                },
            )
            bucket["session_count"] += 1
            bucket["total_minutes"] += record.duration_minutes
            bucket["context_switches"] += record.context_switches
            bucket["session_ids"].append(record.session_id)

        high_periods: list[dict[str, Any]] = []
        for bucket in windows.values():
            window_hours = bucket["total_minutes"] / 60.0
            rate = round(bucket["context_switches"] / window_hours, 2)
            if bucket["context_switches"] > 0 and rate >= self.context_switch_threshold_per_hour:
                high_periods.append(
                    {
                        "window_start": bucket["window_start"],
                        "session_count": bucket["session_count"],
                        "total_minutes": round(bucket["total_minutes"], 2),
                        "context_switches": bucket["context_switches"],
                        "switches_per_hour": rate,
                        "session_ids": bucket["session_ids"],
                    }
                )

        return high_sessions, high_periods

    def _analyze_interruptions(self, records: Sequence[ActivityRecord]) -> dict[str, Any]:
        """Summarize interruption counts, rates, and affected activity categories."""
        by_type: dict[str, int] = defaultdict(int)
        interrupted_count = 0
        peak_record: ActivityRecord | None = None

        for record in records:
            by_type[record.activity_type] += record.interruption_count
            if record.interruption_count > 0:
                interrupted_count += 1
                if peak_record is None or record.interruption_count > peak_record.interruption_count:
                    peak_record = record

        peak_summary = (
            {
                "session_id": peak_record.session_id,
                "timestamp": peak_record.timestamp.isoformat(),
                "activity_type": peak_record.activity_type,
                "interruption_count": peak_record.interruption_count,
            }
            if peak_record is not None
            else None
        )

        return {
            "interrupted_session_count": interrupted_count,
            "interrupted_session_ratio": round(interrupted_count / len(records), 2),
            "interruptions_by_activity_type": dict(sorted(by_type.items())),
            "peak_interruption_session": peak_summary,
        }

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Estimate cognitive load indicators from switching frequency, interruptions, and fragmentation."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "threshold_per_hour": self.context_switch_threshold_per_hour,
                    "interruption_threshold_per_hour": self.interruption_threshold_per_hour,
                    "input_record_count": len(records),
                    "total_valid_sessions": 0,
                    "skipped_invalid_records": len(invalid_reasons),
                    "total_duration_minutes": 0.0,
                    "total_context_switches": 0,
                    "context_switches_per_hour": 0.0,
                    "activity_transitions": 0,
                    "activity_transition_rate": 0.0,
                    "total_interruptions": 0,
                    "interruptions_per_hour": 0.0,
                    "interrupted_session_count": 0,
                    "interrupted_session_ratio": 0.0,
                    "interruptions_by_activity_type": {},
                    "peak_interruption_session": None,
                    "short_session_count": 0,
                    "short_session_ratio": 0.0,
                    "fragmentation_index": 0.0,
                    "fragmentation_level": "Insufficient Data",
                    "high_switching_sessions": [],
                    "high_switching_periods": [],
                    "estimated_load_score": None,
                    "estimated_load_level": "Insufficient Data",
                    "is_estimated_indicator": True,
                    "low_sample_confidence": True,
                    "indicator_explanation": (
                        "Insufficient valid activity data to estimate cognitive load indicators."
                    ),
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=(
                    "Insufficient valid activity data. Estimated indicator cannot be computed."
                ),
            )

        total_duration = round(sum(r.duration_minutes for r in valid_records), 2)
        total_hours = total_duration / 60.0
        total_switches = sum(r.context_switches for r in valid_records)
        total_interruptions = sum(r.interruption_count for r in valid_records)

        switches_per_hour = round(total_switches / total_hours, 2)
        interruptions_per_hour = round(total_interruptions / total_hours, 2)

        activity_transitions = sum(
            1
            for prev, curr in zip(valid_records, valid_records[1:])
            if prev.activity_type != curr.activity_type
        )
        transition_rate = (
            round(activity_transitions / (len(valid_records) - 1), 2)
            if len(valid_records) >= 2
            else 0.0
        )

        short_sessions = sum(
            1 for r in valid_records if r.duration_minutes < self.short_session_cutoff_minutes
        )
        short_session_ratio = round(short_sessions / len(valid_records), 2)

        switch_pressure = min(
            1.0, switches_per_hour / (self.context_switch_threshold_per_hour * 2.0)
        )
        interruption_pressure = min(
            1.0, interruptions_per_hour / (self.interruption_threshold_per_hour * 2.0)
        )

        fragmentation_index = round(
            (0.40 * short_session_ratio)
            + (0.35 * switch_pressure)
            + (0.25 * interruption_pressure),
            2,
        )
        fragmentation_level = _categorize_fragmentation(fragmentation_index)

        estimated_load_score = round(
            (45.0 * switch_pressure)
            + (35.0 * interruption_pressure)
            + (20.0 * short_session_ratio),
            2,
        )
        estimated_load_level = _categorize_load_score(estimated_load_score)

        high_sessions, high_periods = self._analyze_switching_periods(valid_records)
        interruption_patterns = self._analyze_interruptions(valid_records)
        low_sample_confidence = len(valid_records) < 2 or total_duration < 15.0

        confidence_note = (
            " Limited sample size reduces indicator reliability." if low_sample_confidence else ""
        )
        explanation = (
            f"Estimated {estimated_load_level} load ({estimated_load_score:.1f}/100): "
            f"{switches_per_hour:.2f} context switches/hr (threshold "
            f"{self.context_switch_threshold_per_hour}/hr), {interruptions_per_hour:.2f} "
            f"interruptions/hr, {short_session_ratio * 100:.0f}% short sessions "
            f"(<{self.short_session_cutoff_minutes} min), and {len(high_periods)} high-switching "
            f"hourly period(s).{confidence_note}"
        )

        return AnalyticsResult(
            analyzer=self.name,
            status="rule_based",
            record_count=len(valid_records),
            metrics={
                "threshold_per_hour": self.context_switch_threshold_per_hour,
                "interruption_threshold_per_hour": self.interruption_threshold_per_hour,
                "input_record_count": len(records),
                "total_valid_sessions": len(valid_records),
                "skipped_invalid_records": len(invalid_reasons),
                "total_duration_minutes": total_duration,
                "total_context_switches": total_switches,
                "context_switches_per_hour": switches_per_hour,
                "activity_transitions": activity_transitions,
                "activity_transition_rate": transition_rate,
                "total_interruptions": total_interruptions,
                "interruptions_per_hour": interruptions_per_hour,
                **interruption_patterns,
                "short_session_count": short_sessions,
                "short_session_ratio": short_session_ratio,
                "fragmentation_index": fragmentation_index,
                "fragmentation_level": fragmentation_level,
                "high_switching_sessions": high_sessions,
                "high_switching_periods": high_periods,
                "estimated_load_score": estimated_load_score,
                "estimated_load_level": estimated_load_level,
                "is_estimated_indicator": True,
                "low_sample_confidence": low_sample_confidence,
                "indicator_explanation": explanation,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=(
                "Estimated rule-based cognitive load indicator derived from ActivityRecord "
                "metadata (context switches, interruptions, and interval duration); not a direct "
                "or scientifically validated cognitive measurement."
            ),
        )
