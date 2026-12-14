"""Cognitive load analysis module (initial foundation interface)."""

from __future__ import annotations

from typing import Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.data.models import ActivityRecord


class CognitiveLoadAnalyzer(BaseAnalyzer):
    """Baseline scaffold for future cognitive load estimation from context switches."""

    name = "cognitive_load"

    def __init__(self, context_switch_threshold_per_hour: int = 6) -> None:
        self.context_switch_threshold_per_hour = context_switch_threshold_per_hour

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Compute initial baseline context-switching counts across activity intervals."""
        total_switches = sum(record.context_switches for record in records)
        total_interruptions = sum(record.interruption_count for record in records)
        return AnalyticsResult(
            analyzer=self.name,
            status="foundation_baseline",
            record_count=len(records),
            metrics={
                "threshold_per_hour": self.context_switch_threshold_per_hour,
                "total_context_switches": total_switches,
                "total_interruptions": total_interruptions,
            },
            notes="Initial foundation baseline only; full cognitive load scoring is planned.",
        )
